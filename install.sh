python3 -m venv .venv
venv/bin/pip install -r requirements.txt

read -p "Please input your message for it: " content
printf '%s\n' "$content" > prompt/memo.txt