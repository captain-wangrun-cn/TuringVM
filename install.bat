python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

set /p "content=请输入你给它的留言: "
echo %content%>prompt\memo.txt