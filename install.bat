python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

set /p "content=Please input your message for it: "
echo %content%>prompt\memo.txt