import os

from dotenv import load_dotenv

print("python-dotenv module imported successfully")
load_dotenv()
print("load_dotenv executed successfully")
print(f"MY_TEST_VAR = {os.getenv('MY_TEST_VAR', 'Not set')}")
