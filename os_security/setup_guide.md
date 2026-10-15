# Setup Guide & Environment Preparation (Week 1)

## 1. System Dependencies (Ubuntu 22.04)
Run the following commands in your Ubuntu terminal:

sudo apt update

sudo apt install -y python3-pip python3-venv portaudio19-dev python3-pyaudio

## 2. Virtual Environment Setup
Run these commands to create and activate the virtual environment:

python3 -m venv venv

source venv/bin/activate

## 3. Install Project Requirements
Run this command to install all dependencies:

pip install -r requirements.txt
