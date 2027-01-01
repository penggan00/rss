
mkdir ~/rss
git clone https://github.com/penggan00/rss.git
git clone https://github.com/DIYgod/RSSHub.git
git clone https://github.com/penggan00/penggan00.github.io.git

# 
/bin/bash ~/rss/github.sh
chmod +x ~/rss/github.sh

sudo docker-compose pull
sudo docker-compose down
docker-compose up -d
systemctl restart docker # 重启 Docker

```
# 安装依赖
python3 -m pip install -r requirements.txt
# 生成依赖
pip freeze > requirements.txt
```
~/rss/rss_venv/bin/pip install html5lib
# 创建虚拟环境
cd ~/rss
sudo apt update
sudo apt install python3-venv
python3 -m venv rss_venv
# 激活虚拟环境
source rss_venv/bin/activate
```
bash -c "$(curl -fsSL https://raw.githubusercontent.com/penggan00/ss/main/github.sh)"

(crontab -l 2>/dev/null | grep -Fv "penggan00/ss/main/github.sh"; echo "0 20 * * * bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/penggan00/ss/main/github.sh)\"") | crontab -

~/rss/rss_venv/bin/python ~/rss/rss.py
~/rss/rss_venv/bin/python ~/rss/mail.py
~/rss/rss_venv/bin/python ~/rss/usd.py

```
crontab -e
(crontab -l 2>/dev/null | grep -v 'rss\.sh'; echo "5,15,25,35,45,55 * * * * /bin/bash ~/rss/rss.sh") | crontab -
(crontab -l 2>/dev/null | grep -v 'rss\.sh'; echo "*/10 * * * * /bin/bash ~/rss/rss.sh") | crontab -

(crontab -l 2>/dev/null | grep -v 'cron\.sh'; echo "* * * * * /bin/bash ~/rss/cron.sh") | crontab -
(crontab -l 2>/dev/null | grep -v 'mail\.sh'; echo "*/5 * * * * /bin/bash ~/rss/mail.sh") | crontab -
(crontab -l 2>/dev/null | grep -v 'github\.sh'; echo "24 14 * * * /bin/bash ~/rss/github.sh") | crontab -
(crontab -l 2>/dev/null | grep -v 'usd\.sh'; echo "10 06,12,16,23 * * 1-5 /bin/bash ~/rss/usd.sh") | crontab -
(crontab -l 2>/dev/null | grep -v 'usd\.sh'; echo "10 06 * * 6-7 /bin/bash ~/rss/usd.sh") | crontab -
(crontab -l 2>/dev/null | grep -v 'rssmail\.sh'; echo "22 2 * * * /bin/bash ~/rss/rssmail.sh") | crontab -
# f2g
crontab -l 2>/dev/null | grep -v -E 'rc-service sing-box|~/rss/usd.sh|~/rss/mail.sh|~/rss/github.sh|/rss/rss.sh' > /tmp/cron_new
cat >> /tmp/cron_new << 'EOF'
0 5 * * * /sbin/rc-service sing-box restart
10 06 * * * /bin/bash ~/rss/usd.sh
10 16,23 * * 1-5 /bin/bash ~/rss/usd.sh
*/5 * * * * /bin/bash ~/rss/mail.sh
0 18 * * * /bin/bash ~/rss/github.sh
5,15,25,35,45,55 * * * * /bin/bash ~/rss/rss.sh
EOF
crontab /tmp/cron_new
rm -f /tmp/cron_new
crontab -l

```
# alpine
(crontab -l 2>/dev/null | grep -v 'github\.sh'; echo "0 18 * * * /bin/bash ~/rss/github.sh >> ~/rss_cron.log 2>&1") | awk '!seen[$0]++' | crontab -

chmod +x ~/rss/github.sh && \
#( crontab -l 2>/dev/null | grep -v '~/rss/mail.sh'; echo "*/5 * * * * ~/rss/mail.sh >> ~/rss/cron.log 2>&1" ) | crontab - && \
#rc-update add crond default 2>/dev/null; rc-service crond start 2>/dev/null; \
echo "✅ 完成" && crontab -l

```
# 退出虚拟环境
deactivate
```
\d rss_status  -- 查看rss_status表的结构
SELECT * FROM rss_status LIMIT 5;

```
#  sql
CREATE DATABASE rss_status;
\c rss_status
``` 

**youtube**
```
/sub https://www.youtube.com/feeds/videos.xml?channel_id=UCvijahEyGtvMpmMHBu4FS2w https://www.youtube.com/feeds/videos.xml?channel_id=UC96OvMh0Mb_3NmuE8Dpu7Gg https://www.youtube.com/feeds/videos.xml?channel_id=UCQoagx4VHBw3HkAyzvKEEBA https://www.youtube.com/feeds/videos.xml?channel_id=UCbCCUH8S3yhlm7__rhxR2QQ https://www.youtube.com/feeds/videos.xml?channel_id=UCMtXiCoKFrc2ovAGc1eywDg https://www.youtube.com/feeds/videos.xml?channel_id=UCii04BCvYIdQvshrdNDAcww https://www.youtube.com/feeds/videos.xml?channel_id=UCJMEiNh1HvpopPU3n9vJsMQ https://www.youtube.com/feeds/videos.xml?channel_id=UCYjB6uufPeHSwuHs8wovLjg https://www.youtube.com/feeds/videos.xml?channel_id=UCSs4A6HYKmHA2MG_0z-F0xw https://www.youtube.com/feeds/videos.xml?channel_id=UCZDgXi7VpKhBJxsPuZcBpgA https://www.youtube.com/feeds/videos.xml?channel_id=UCxukdnZiXnTFvjF5B5dvJ5w https://www.youtube.com/feeds/videos.xml?channel_id=UCUfT9BAofYBKUTiEVrgYGZw https://www.youtube.com/feeds/videos.xml?channel_id=UC51FT5EeNPiiQzatlA2RlRA https://www.youtube.com/feeds/videos.xml?channel_id=UCDD8WJ7Il3zWBgEYBUtc9xQ https://www.youtube.com/feeds/videos.xml?channel_id=UCWurUlxgm7YJPPggDz9YJjw https://www.youtube.com/feeds/videos.xml?channel_id=UCvENMyIFurJi_SrnbnbyiZw https://www.youtube.com/feeds/videos.xml?channel_id=UCmhbF9emhHa-oZPiBfcLFaQ https://www.youtube.com/feeds/videos.xml?channel_id=UC3BNSKOaphlEoK4L7QTlpbA
```