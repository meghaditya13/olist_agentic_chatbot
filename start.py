"""Startup script for Olist chatbot with environment checks"""

import os
import sys
import subprocess
import zipfile
import gdown
from pathlib import Path

def check_python_version():
    """Check if Python version is compatible"""
    if sys.version_info < (3, 8):
        print("❌ Python 3.8 or higher is required")
        print(f"Current version: {sys.version}")
        return False
    print(f"✓ Python version: {sys.version.split()[0]}")
    return True

def check_dependencies():
    """Check if required packages are installed"""
    required_packages = [
        'fastapi', 'uvicorn', 'duckdb', 'pandas', 
        'plotly', 'pydantic'
    ]
    
    missing_packages = []
    
    for package in required_packages:
        try:
            __import__(package.replace('-', '_'))
            print(f"✓ {package}")
        except ImportError:
            missing_packages.append(package)
            print(f"❌ {package}")
    
    if missing_packages:
        print(f"\nMissing packages: {', '.join(missing_packages)}")
        print("Install with: pip install -r requirements.txt")
        return False
    
    return True


def download_from_drive(url, output="data.zip"):
    if not os.path.exists(output):
        print("📦 Downloading dataset from Google Drive...")
        gdown.download(url, output, quiet=False)
        print("✅ Download complete.")

    print("📂 Extracting...")
    with zipfile.ZipFile(output, "r") as zip_ref:
        zip_ref.extractall("data")
    
    os.remove(output)
    return True


def check_data_files():
    """Check if CSV data files exist"""
    data_dir = Path("data")
    
    required_files = [
        'olist_customers_dataset.csv',
        'olist_geolocation_dataset.csv',
        'olist_orders_dataset.csv',
        'olist_order_items_dataset.csv',
        'olist_order_payments_dataset.csv',
        'olist_order_reviews_dataset.csv',
        'olist_products_dataset.csv',
        'olist_sellers_dataset.csv',
        'product_category_name_translation.csv'
    ]
    
    if not data_dir.exists():
        print(f"❌ Data directory '{data_dir}' not found")
        google_drive_url = "https://drive.google.com/file/d/1-ZNLwzcdOHYnlprCJlwWroxUSwx2OigZ/view?usp=sharing"
        download_from_drive(google_drive_url)
        return True
    
    return True
  #  missing_files = []
 #   for file in required_files:
 #       file_path = data_dir / file
 #       if file_path.exists():
 #           print(f"✓ {file}")
 #       else:
 #           missing_files.append(file)
 #           print(f"❌ {file}")
    
#    if missing_files:
#        print(f"\nMissing data files: {len(missing_files)}")
#        print("Please download the Olist dataset and place CSV files in the 'data' directory")
#        return False
#    

def check_api_key():
    """Check if Gemini API key is set"""
    api_key = os.getenv("GEMINI_API_KEY")
    
    if not api_key:
        print("❌ GEMINI_API_KEY environment variable not set")
        print("\nTo set your API key:")
        print("Windows: set GEMINI_API_KEY=your-api-key-here")
        print("Linux/Mac: export GEMINI_API_KEY='your-api-key-here'")
        print("\nGet your API key from: https://makersuite.google.com/app/apikey")
        return False
    
    print("✓ GEMINI_API_KEY is set")
    return True

def run_tests():
    """Run basic functionality tests"""
    print("\nRunning basic tests...")
    
    try:
        result = subprocess.run([sys.executable, "test_chatbot.py"], 
                              capture_output=True, text=True, timeout=60)
        
        if result.returncode == 0:
            print("✓ Basic tests passed")
            return True
        else:
            print("❌ Some tests failed")
            print("Test output:", result.stdout)
            if result.stderr:
                print("Errors:", result.stderr)
            return False
    
    except subprocess.TimeoutExpired:
        print("❌ Tests timed out")
        return False
    except Exception as e:
        print(f"❌ Error running tests: {e}")
        return False

def start_application():
    """Start the FastAPI application"""
    print("\n🚀 Starting Olist Chatbot...")
    print("Opening http://localhost:8000")
    print("Press Ctrl+C to stop the server")
    
    try:
        subprocess.run([
            sys.executable, "-m", "uvicorn", 
            "main:app", 
            "--host", "0.0.0.0", 
            "--port", "8000", 
            "--reload"
        ])
    except KeyboardInterrupt:
        print("\n👋 Shutting down...")
    except Exception as e:
        print(f"❌ Error starting application: {e}")

def main():
    """Main startup routine"""
    print("=" * 60)
    print("🤖 OLIST AGENTIC DATA CHATBOT")
    print("=" * 60)
    print("Checking system requirements...\n")
    
    # Run all checks
    checks = [
        ("Python Version", check_python_version),
        ("Dependencies", check_dependencies),
        ("Data Files", check_data_files),
        ("API Key", check_api_key)
    ]
    
    all_passed = True
    
    for check_name, check_func in checks:
        print(f"\n{check_name}:")
        if not check_func():
            all_passed = False
    
    if not all_passed:
        print("\n❌ System requirements not met. Please fix the issues above.")
        return
    
    print("\n✅ All system checks passed!")
    
    # Ask user if they want to run tests
#    response = input("\nRun functionality tests? (y/n): ").lower().strip()
#    if response == 'y':
#       if not run_tests():
#           response = input("\nSome tests failed. Continue anyway? (y/n): ").lower().strip()
#            if response != 'y':
#                return
    
    # Start the application
    start_application()

if __name__ == "__main__":
    main()
