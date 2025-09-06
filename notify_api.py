from flask import Flask, request, jsonify,abort, send_file
from twilio.rest import Client
from dotenv import load_dotenv
import os
import io
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from flask_cors import CORS
from geopy.geocoders import Nominatim
from geopy.distance import geodesic
from openai import OpenAI
import requests
import mysql.connector
from mysql.connector import Error
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
# ------------------ Setup ------------------
app = Flask(__name__)
CORS(app)
load_dotenv()

user_name=os.getenv("USER_NAME")
password=os.getenv("DB_PASSWORD")
DB_CONFIG = {
    'host': 'localhost',      # your MySQL host
    'user': user_name,  # your MySQL username
    'password': password,  # your MySQL password
    'database': 'sos_women_db'    # your MySQL database name
}

# Twilio setup
account_sid = os.getenv("TWILIO_ACCOUNT_SID")
auth_token = os.getenv("TWILIO_AUTH_TOKEN")
twilio_sms_from = os.getenv("TWILIO_SMS_FROM")
twilio_sms_to = os.getenv("TWILIO_SMS_TO")
twilio_whatsapp_from = os.getenv("TWILIO_WHATSAPP_FROM")
twilio_whatsapp_to = os.getenv("TWILIO_WHATSAPP_TO")
twilio_client = Client(account_sid, auth_token)

# Email setup
email_sender = os.getenv("EMAIL_SENDER")
email_receiver = os.getenv("EMAIL_RECEIVER")
email_password = os.getenv("EMAIL_PASSWORD")

# OpenAI setup
openai_client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Geolocation setup
geolocator = Nominatim(user_agent="safety-ai")
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

# ------------------ Helpers ------------------
def get_nearby_places(lat, lon, amenity, min_results=2, initial_radius=5000, step=5000, max_radius=30000):
    radius = initial_radius
    places = []

    while len(places) < min_results and radius <= max_radius:
        query = f"""
        [out:json];
        node(around:{radius},{lat},{lon})[amenity={amenity}];
        out;
        """
        try:
            res = requests.post(OVERPASS_URL, data=query, timeout=10)
            res.raise_for_status()
            data = res.json()
        except Exception:
            return []

        places = []
        for element in data.get("elements", []):
            name = element.get("tags", {}).get("name")
            if name:
                dist = geodesic((lat, lon), (element["lat"], element["lon"])).km
                places.append((name, dist))

        radius += step

    return sorted(places, key=lambda x: x[1])[:min_results]

# ------------------ Routes ------------------

from datetime import datetime

def clean_datetime(dt_str):
    if not dt_str:
        return None
    try:
        # Example input: '2025-08-06T16:46:57.362Z'
        dt_str = dt_str.replace('T', ' ').replace('Z', '')
        # Remove milliseconds if present
        dt_str = dt_str.split('.')[0]
        # Optional: parse to validate
        datetime.strptime(dt_str, '%Y-%m-%d %H:%M:%S')
        return dt_str
    except Exception:
        return None


# Then use these variables in your query parameters instead of raw strings

def get_db_connection():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except Error as e:
        print(f"Error connecting to MySQL: {e}")
        return None
@app.route("/sos-media-evidence", methods=["GET"])
def get_all_sos_evidence():
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Step 1: Fetch all SOS events (user details included here)
        cursor.execute("""
            SELECT *
            FROM sos_events
            ORDER BY timestamp DESC
        """)
        all_sos = cursor.fetchall()

        # Step 2: Attach media + notifications
        for sos in all_sos:
            # Media
            cursor.execute("""
                SELECT id, media_type, media_data
                FROM sos_media
                WHERE sos_id = %s
            """, (sos["id"],))
            sos["media"] = cursor.fetchall()

            # Notifications
            cursor.execute("""
                SELECT id,  sms_status, whatsapp_status, email_status
                FROM notifications
                WHERE sos_id = %s
                ORDER BY id DESC
            """, (sos["id"],))
            sos["notifications"] = cursor.fetchall()

        conn.close()

        return jsonify({
            "status": "success",
            "total": len(all_sos),
            "data": all_sos
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/sos", methods=["GET"])
def get_all_sos():
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT *
            FROM sos_events
            ORDER BY timestamp DESC
        """)
        all_sos = cursor.fetchall()

        conn.close()

        return jsonify({
            "status": "success",
            "total": len(all_sos),
            "data": all_sos
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500
@app.route("/sos/<int:sos_id>", methods=["GET"])
def get_sos(sos_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Get SOS event
        cursor.execute("SELECT * FROM sos_events WHERE id = %s", (sos_id,))
        event = cursor.fetchone()

        if not event:
            return jsonify({"error": "SOS not found"}), 404

        # Get related media
        cursor.execute(
            "SELECT id, media_type, media_data FROM sos_media WHERE sos_id = %s",
            (sos_id,)
        )
        media = cursor.fetchall()

        # Get related notifications
        cursor.execute(
            """
            SELECT id, notification_sent_at, notification_url, email_status,
                   sms_sid, sms_status, whatsapp_sid, whatsapp_status
            FROM notifications
            WHERE sos_id = %s
            """,
            (sos_id,)
        )
        notifications = cursor.fetchall()

        conn.close()

        # Combine everything
        event["media"] = media
        event["notifications"] = notifications

        return jsonify({
            "status": "success",
            "data": event
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/sos/<int:sos_id>", methods=["DELETE"])
def delete_sos(sos_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # Delete in order: child tables first
        cursor.execute("DELETE FROM sos_media WHERE sos_id = %s", (sos_id,))
        cursor.execute("DELETE FROM notifications WHERE sos_id = %s", (sos_id,))
        cursor.execute("DELETE FROM sos_events WHERE id = %s", (sos_id,))

        conn.commit()
        conn.close()

        return jsonify({
            "status": "success",
            "message": f"Deleted all records for sos_id {sos_id}"
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500

# POST /notifications - add a new notification
@app.route("/sos", methods=["POST"])
def add_sos():
    data = request.get_json()
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400

    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        timestamp = clean_datetime(data.get("timestamp"))

        # Step 1: Insert into sos_events
        cursor.execute("""
            INSERT INTO sos_events (
                user_id, name, address, contact, email,
                emergency1, emergency2, lat, lng, timestamp, sosType
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            data.get("user_id"),
            data.get("name"),
            data.get("address"),
            data.get("contact"),
            data.get("email"),
            data.get("emergency1"),
            data.get("emergency2"),
            data.get("lat"),
            data.get("lng"),
            timestamp,
            data.get("sosType", "SOS-Voice")
        ))

        sos_id = cursor.lastrowid  # get the new sos_event id

        # Step 2: Insert into sos_media if media present
        if data.get("voice"):
            cursor.execute("""
                INSERT INTO sos_media (sos_id, media_type, media_data)
                VALUES (%s, %s, %s)
            """, (sos_id, "voice", data["voice"]))

        if data.get("photo"):
            for photo in data["photo"]:  # iterate array
                cursor.execute("""
                    INSERT INTO sos_media (sos_id, media_type, media_data)
                    VALUES (%s, %s, %s)
                """, (sos_id, "photo", photo))

        conn.commit()
        conn.close()

        return jsonify({"status": "success", "sos_id": sos_id}), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/sos_media", methods=["GET"])
def get_sos_media():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM sos_media")
    rows = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify(rows)

@app.route("/notifications", methods=["POST"])
def add_notification():
    data = request.get_json()
    if not data:
        return jsonify({"error": "Missing JSON body"}), 400
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        notification_sent_at = clean_datetime(data.get("notification_sent_at"))

        cursor.execute("""
            INSERT INTO notifications (
                sos_id, notification_sent_at, notification_url,
                email_status, sms_sid, sms_status,
                whatsapp_sid, whatsapp_status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            data.get("sos_id"),   # 🔗 foreign key
            notification_sent_at,
            data.get("notification_url"),
            data.get("email_status"),
            data.get("sms_sid"),
            data.get("sms_status"),
            data.get("whatsapp_sid"),
            data.get("whatsapp_status")
        ))

        conn.commit()
        new_id = cursor.lastrowid
        conn.close()

        # Return inserted details
        return jsonify({
            "status": "success",
            "notification_id": new_id,
            "sos_id": data.get("sos_id"),
            "notification_sent_at": str(notification_sent_at),
            "notification_url": data.get("notification_url"),
            "email_status": data.get("email_status"),
            "sms_sid": data.get("sms_sid"),
            "sms_status": data.get("sms_status"),
            "whatsapp_sid": data.get("whatsapp_sid"),
            "whatsapp_status": data.get("whatsapp_status")
        }), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/dashboard_stats", methods=["GET"])
def dashboard_stats():
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # 1. User stats
        cursor.execute("SELECT COUNT(*) as total_users FROM sos_events")
        total_users = cursor.fetchone()["total_users"]

        cursor.execute("""
            SELECT COUNT(DISTINCT user_id) as active_users 
            FROM sos_events
        """)
        active_users = cursor.fetchone()["active_users"]

        inactive_users = total_users - active_users

        # 2. SOS stats
        cursor.execute("SELECT COUNT(*) as total_sos FROM sos_events")
        total_sos = cursor.fetchone()["total_sos"]

        cursor.execute("""
            SELECT sosType, COUNT(*) as count 
            FROM sos_events GROUP BY sosType
        """)
        sos_type_counts = cursor.fetchall()

        cursor.execute("""
                SELECT lat, lng, COUNT(*) as count
                FROM sos_events
                GROUP BY lat, lng
                ORDER BY count DESC
                LIMIT 5
            """)


        top_locations = cursor.fetchall()

        # 3. Notification stats
        cursor.execute("SELECT COUNT(*) as total_notifications FROM notifications")
        total_notifications = cursor.fetchone()["total_notifications"]

        cursor.execute("""
            SELECT 
                SUM(CASE WHEN email_status = 'sent' THEN 1 ELSE 0 END) as email_delivered,
                SUM(CASE WHEN sms_status = 'sent' THEN 1 ELSE 0 END) as sms_delivered,
                SUM(CASE WHEN whatsapp_status = 'sent' THEN 1 ELSE 0 END) as whatsapp_delivered
            FROM notifications
        """)
        notif_status = cursor.fetchone()

        conn.close()

        return jsonify({
            "users": {
                "total": total_users,
                "active": active_users,
                "inactive": inactive_users
            },
            "sos": {
                "total": total_sos,
                "by_type": sos_type_counts,
                "top_locations": top_locations
            },
            "notifications": {
                "total": total_notifications,
                "delivered": notif_status
            }
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/dashboard_stats/<user_id>", methods=["GET"])
def dashboard_stats_user(user_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # Total SOS for this user
        cursor.execute("""
            SELECT COUNT(*) as total_sos
            FROM sos_events
            WHERE user_id = %s
        """, (user_id,))
        total_sos = cursor.fetchone()["total_sos"]

        # SOS count by type
        cursor.execute("""
            SELECT sosType, COUNT(*) as count
            FROM sos_events
            WHERE user_id = %s
            GROUP BY sosType
        """, (user_id,))
        sos_type_counts = cursor.fetchall()

        # All lat/lng positions for this user
        cursor.execute("""
            SELECT lat, lng, timestamp
            FROM sos_events
            WHERE user_id = %s
            ORDER BY timestamp ASC
        """, (user_id,))
        positions = cursor.fetchall()  # list of dicts: {"lat": ..., "lng": ..., "timestamp": ...}

        # Notifications sent for this user
        cursor.execute("""
            SELECT COUNT(*) as total_notifications,
                   SUM(CASE WHEN email_status='sent' THEN 1 ELSE 0 END) as email_sent,
                   SUM(CASE WHEN sms_status='sent' THEN 1 ELSE 0 END) as sms_sent,
                   SUM(CASE WHEN whatsapp_status='sent' THEN 1 ELSE 0 END) as whatsapp_sent
            FROM notifications n
            JOIN sos_events s ON n.sos_id = s.id
            WHERE s.user_id = %s
        """, (user_id,))
        notif_status = cursor.fetchone()

        conn.close()

        return jsonify({
            "user_id": user_id,
            "total_sos": total_sos,
            "sos_by_type": sos_type_counts,
            "positions": positions,
            "notifications": notif_status
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# GET /notifications - get all notifications
@app.route("/notifications", methods=["GET"])
def get_notifications():
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)  # For mysql-connector-python
        cursor.execute("SELECT * FROM notifications ORDER BY id DESC")
        rows = cursor.fetchall()
        conn.close()

        notifications = [dict(row) for row in rows]
        return jsonify(notifications)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# GET /notifications/<int:id> - get notification by id
@app.route("/notifications/<int:notification_id>", methods=["GET"])
def get_notification(notification_id):
    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)  # For mysql-connector-python
        cursor.execute("SELECT * FROM notifications WHERE id = %s", (notification_id,))

        row = cursor.fetchone()
        conn.close()

        if row is None:
            return jsonify({"error": "Notification not found"}), 404

        notification = dict(row)
        return jsonify(notification)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/notify", methods=["GET"])
def notify():
    lat = request.args.get("lat")
    lon = request.args.get("lon")
    name = request.args.get("name")
    phone_number = request.args.get("phone_number")

    if not lat or not lon or not name or not phone_number:
        return jsonify({"error": "Missing 'lat', 'lon', 'name', or 'phone_number' parameters"}), 400

    maps_url = f"https://www.google.com/maps?q={lat},{lon}"
    message_body = f"""
🚨 Alert!

User Details:
Name: {name}
Phone: {phone_number}

Location:
Latitude: {lat}
Longitude: {lon}
Google Maps: {maps_url}
"""

    result = {}

    # WhatsApp Notification
    try:
        whatsapp_msg = twilio_client.messages.create(
            from_=twilio_whatsapp_from,
            to=twilio_whatsapp_to,
            body=message_body
        )
        result["whatsapp_status"] = "sent"
        result["whatsapp_sid"] = whatsapp_msg.sid
    except Exception as e:
        result["whatsapp_status"] = "failed"
        result["whatsapp_error"] = str(e)

    # SMS Notification
    try:
        sms_msg = twilio_client.messages.create(
            from_=twilio_sms_from,
            to=twilio_sms_to,
            body=message_body
        )
        result["sms_status"] = "sent"
        result["sms_sid"] = sms_msg.sid
    except Exception as e:
        result["sms_status"] = "failed"
        result["sms_error"] = str(e)

    # Email Notification
    try:
        subject = "🚨 AlertBuddy: Location Notification"
        body = message_body

        msg = MIMEMultipart()
        msg["From"] = email_sender
        msg["To"] = email_receiver
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(email_sender, email_password)
            server.send_message(msg)

        result["email_status"] = "sent"
    except Exception as e:
        result["email_status"] = "failed"
        result["email_error"] = str(e)

    return jsonify(result)


@app.route("/ai-suggestion", methods=["GET"])
def ai_suggestion():
    try:
        lat = float(request.args.get("lat"))
        lon = float(request.args.get("lon"))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid or missing lat/lon"}), 400

    try:
        location = geolocator.reverse((lat, lon), language="en", timeout=10)
        address = location.raw.get("address", {})
        city = address.get("city") or address.get("town") or address.get("village") or "Unknown"
        state = address.get("state", "Unknown")
    except Exception:
        city, state = "Unknown", "Unknown"

    hospitals = get_nearby_places(lat, lon, "hospital")
    police_stations = get_nearby_places(lat, lon, "police")

    hospital_names = ", ".join([name for name, _ in hospitals]) or "No hospitals found nearby"
    police_names = ", ".join([name for name, _ in police_stations]) or "No police stations found nearby"

    prompt = (
        f"The traveler is in {city}, {state} (latitude: {lat}, longitude: {lon}). "
        f"1. Suggest 3 concise safety tips for a woman traveling alone here. "
        f"2. Based on actual data, the nearest hospitals are: {hospital_names}. "
        f"3. The nearest police stations are: {police_names}. "
        f"Make the tips clear and location-relevant."
    )

    try:
        chat_response = openai_client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are a helpful assistant specialized in women's travel safety and local emergency assistance."},
                {"role": "user", "content": prompt},
            ],
        )
        tips_text = chat_response.choices[0].message.content.strip()
        safety_tips = [tip.strip(" -•") for tip in tips_text.split("\n") if tip.strip()]
    except Exception as e:
        return jsonify({"error": str(e), "safety_tips": []}), 500

    return jsonify({
        "location": {
            "latitude": lat,
            "longitude": lon,
            "city": city,
            "state": state
        },
        "safety_tips": safety_tips,
        "help_places": {
            "hospitals": [f"{name} ({dist:.2f} km)" for name, dist in hospitals],
            "police_stations": [f"{name} ({dist:.2f} km)" for name, dist in police_stations],
        }
    })
@app.route("/ai-report-summary", methods=["POST"])
def ai_report_summary():
    try:
        req_data = request.get_json()
        records = req_data.get("records", [])
        
        if not records:
            return jsonify({"error": "No report data provided", "summary": ""}), 400

        # Build AI prompt
        prompt = f"""
You are a report analyst. Summarize the following SOS incident records. 
Please provide:
1. Total number of records
2. Distribution of SOS types
3. Frequent users (if any)
4. Any trends or unusual observations
Make it concise, structured, and easy to understand.

Here are the records:
{records}
"""

        # Call OpenAI
        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",   # faster + cheaper
            messages=[
                {"role": "system", "content": "You are an expert report analyst."},
                {"role": "user", "content": prompt}
            ]
        )

        # ✅ Access message content correctly
        summary = response.choices[0].message.content.strip()

        return jsonify({
            "summary": summary,
            "record_count": len(records)
        })

    except Exception as e:
        import traceback
        print(traceback.format_exc())
        return jsonify({"error": str(e), "summary": ""}), 500


# ------------------ Run ------------------
if __name__ == "__main__":
    app.run(debug=True)
