import os
from dotenv import load_dotenv

print("dotenv imported successfully")
load_dotenv()
print("load_dotenv executed")
print(os.getenv("MY_TEST_VAR"))