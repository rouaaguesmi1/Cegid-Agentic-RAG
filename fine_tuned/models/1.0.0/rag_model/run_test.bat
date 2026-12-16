@echo off
title Cegid RAG Model - Interactive Test
echo Activating virtual environment...
cd /d C:\Users\rouaa\OneDrive\Documents\rag-system\fine_tuned
call .venv\Scripts\activate
cd models\1.0.0\rag_model
python test.py
pause