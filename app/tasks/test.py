import os

print(os.getcwd())

file_path = os.getcwd() + '/app/storage/app/exports/331c6f9b-ae4a-417e-9ade-f96a56b52c61_All_Participants.csv'

print(file_path)
if not os.path.exists(file_path):
    print("File does not exist")
else:
    print("File exists")

print(os.path.exists(file_path))