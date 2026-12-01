python3 -m venv .venv
venv/bin/pip install -r requirements.txt

read -p "请输入你给它的留言: " content
printf '%s\n' "$content" > prompt/memo.txt