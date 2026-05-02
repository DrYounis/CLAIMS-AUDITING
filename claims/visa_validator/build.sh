#!/bin/bash
# Build script for VisaValidator.java → visa_validator.jar
cd "$(dirname "$0")"

echo "Compiling VisaValidator.java..."
javac VisaValidator.java

if [ $? -ne 0 ]; then
    echo "❌ Compilation failed. Ensure Java JDK is installed: brew install openjdk"
    exit 1
fi

echo "Packaging visa_validator.jar..."
jar cvfe visa_validator.jar VisaValidator VisaValidator.class

if [ $? -eq 0 ]; then
    echo "✅ Build successful: visa_validator/visa_validator.jar"
    echo ""
    echo "Test it:"
    echo "  java -jar visa_validator.jar CLM-001 1234567890 V123456"
else
    echo "❌ JAR packaging failed"
    exit 1
fi
