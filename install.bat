python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

set /p "content=请输入你给它的留言: "
echo %content%>prompt\memo.txt