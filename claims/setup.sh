#!/bin/bash
# Quick Setup Script for CCHI Claims Audit System
# نظام الإعداد السريع لنظام مراجعة المطالبات

echo "=================================================="
echo "  CCHI Claims Audit System - Quick Setup"
echo "  نظام الإعداد السريع - مراجعة المطالبات"
echo "=================================================="
echo ""

# Check Python version
echo "Checking Python version..."
python3 --version

# Create virtual environment (optional but recommended)
echo ""
echo "Creating virtual environment (recommended)..."
read -p "Create virtual environment? (y/n): " create_venv
if [ "$create_venv" == "y" ] || [ "$create_venv" == "Y" ]; then
    python3 -m venv venv
    echo "✓ Virtual environment created"
    echo "  Activate with: source venv/bin/activate"
    source venv/bin/activate
fi

# Install dependencies
echo ""
echo "Installing dependencies..."
pip3 install -r requirements.txt
echo "✓ Dependencies installed"

# Install Playwright browsers
echo ""
echo "Installing Playwright browsers..."
playwright install chromium
echo "✓ Playwright browsers installed"

# Create directories
echo ""
echo "Creating directories..."
mkdir -p input output screenshots
echo "✓ Directories created:"
echo "  - input/ (place your Excel files here)"
echo "  - output/ (audit results will be saved here)"
echo "  - screenshots/ (website screenshots)"

# Create .env file
echo ""
echo "Creating .env file..."
if [ -f .env ]; then
    echo "⚠ .env file already exists"
    read -p "Overwrite? (y/n): " overwrite
    if [ "$overwrite" != "y" ] && [ "$overwrite" != "Y" ]; then
        echo "  Skipping .env creation"
    else
        cp .env.example .env
        echo "✓ .env file created from template"
    fi
else
    cp .env.example .env
    echo "✓ .env file created from template"
fi

echo ""
echo "=================================================="
echo "  SETUP COMPLETE!"
echo "=================================================="
echo ""
echo "NEXT STEPS:"
echo ""
echo "1. Edit .env file with your credentials:"
echo "   - CCHI username/password"
echo "   - NPHIES username/password"
echo "   - TPA username/password"
echo ""
echo "2. Place your Excel files in input/ folder:"
echo "   - hospital_claims.xlsx (from NPHIES)"
echo "   - audit_template.xlsx (your template)"
echo ""
echo "3. Update website selectors in audit_config.py:"
echo "   - Open website in Chrome"
echo "   - Right-click → Inspect"
echo "   - Copy CSS selectors"
echo "   - Update in audit_config.py"
echo ""
echo "4. Run the audit:"
echo "   python3 nphies_audit_workflow.py"
echo ""
echo "=================================================="
echo ""
echo "For detailed setup instructions, see:"
echo "  - SETUP_GUIDE.md"
echo "  - README.md"
echo ""
