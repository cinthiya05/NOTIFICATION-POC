#create a dictionary and items?
# dict={}
# dict['name']='cinthiya'
# dict['age']=20
# print(dict) # try print chceck

# #now print only the values inside the dic?

# print(dict.values())
# print(dict.keys())

list1=['name','age','phone_number']
list2=['cinthiys','20','156448446','name','age']

# now keep list1 as key and list2 values and form a dict

#use list index valu loop, create empty dict append in dic  

# dict={}
# for i in range(len(list1)):
#     dict[list1[i]]=list2[i]
# print(dict)

#create new list3 --> list1+list2
list3=list1+list2
print("list3-->",list3)

#reverse the list without using reverse function use looping in list 
#reverse list3

# reverse_list=[]
# for i in range(len(list3)-1,-1,-1):
#     #ok this to works
#     reverse_list.append(list3[i])
# print(reverse_list)

# n = len(list3)
# for i in range(n // 2):   # only go halfway
#     # swap front and back
#     print("-->i",i)
#     print("-->n-i",n-i)
#     list3[i], list3[n - i - 1] = list3[n - i - 1], list3[i]

# print(list3)

#remove duplicate and print only the originla value in list3 epdi pananu.
#think your logic lita google pathukava ok

# list3=list(dict.fromkeys(list3))
# print(list3)   #--> but ithu oder ah ila ode

# list, dict use panama remove panu epdi nloop loop use panama thana


#so ipo nama kita list3 value iruku athula name age duplicate iruku one min



for i in list3:
    # print(i)
    if i not in result_list:
        print(i)
        result_list.append(i)
    #so condtion logic ena apdina repeat agatah value elam result_list 
    # podanam kadasila atha resulkt_list ah print panannum
    #so if epdi eluthanum result_list list3[i] for exampe list3[0]-->name 
    #atha name result_list kula iruka ilaya pakaum ila apdina appedn pananum irutha panakudatha

print(result_list)