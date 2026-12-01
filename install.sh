python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

read -p "请输入你给它的留言: " content
printf '%s\n' "$content" > prompt/memo.txt