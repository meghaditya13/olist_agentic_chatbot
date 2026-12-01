"""Startup script for Olist chatbot with environment checks"""

import os
import sys
import subprocess
import zipfile
from pathlib import Path

def check_python_version():
    """Check if Python version is compatible"""
    if sys.version_info < (3, 11):
        print("❌ Python 3.11 or higher is required")
        print(f"Current version: {sys.version}")
        return False
    print(f"✓ Python {sys.version.split()[0]} ({sys.executable})")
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
        import gdown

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
    
    if not data_dir.exists():
        print(f"❌ Data directory '{data_dir}' not found")
        google_drive_url = "https://drive.google.com/file/d/1-ZNLwzcdOHYnlprCJlwWroxUSwx2OigZ/view?usp=sharing"
        download_from_drive(google_drive_url)
        return True
    
    return True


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

def start_application():
    """Start the FastAPI application"""
    print("\n🚀 Starting Olist Chatbot...")
    print("Opening http://localhost:8000")
    print("Press Ctrl+C to stop the server")
    
    try:
        subprocess.run([
            sys.executable, "-m", "uvicorn", 
            "app.main:app",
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
    
    start_application()

if __name__ == "__main__":
    # A plain PowerShell prompt may resolve python to the system installation.
    # Select the project's dependencies before importing any third-party module.
    if sys.prefix == sys.base_prefix:
        project_dir = Path(__file__).resolve().parent
        interpreter = Path("Scripts/python.exe" if os.name == "nt" else "bin/python")
        for directory in ("venv", ".venv"):
            python = project_dir / directory / interpreter
            if python.is_file():
                sys.exit(subprocess.call([str(python), str(project_dir / "start.py"), *sys.argv[1:]]))
    main()
