mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/rss-bots.service <<'EOF'
[Unit]
Description=RSS GPT and QQ Telegram bots
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/rss
ExecStart=%h/rss/rss_venv/bin/python %h/rss/run_bots.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
EOF
#开启
systemctl --user daemon-reload
systemctl --user enable --now rss-bots.service
sudo loginctl enable-linger "$USER"


# 查看状态
systemctl --user status rss-bots.service
#journalctl --user -u rss-bots.service -f
# 关掉
systemctl --user disable --now rss-bots.service