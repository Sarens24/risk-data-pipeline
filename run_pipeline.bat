cd /d C:\Projects\risk-data-pipeline
call .venv\Scripts\activate.bat
python run_pipeline.py --simulate-positions >> logs\scheduler.log 2>&1