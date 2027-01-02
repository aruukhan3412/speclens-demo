python3 benchmark/edits.py /tmp/cn --data benchmark/edits-cn.json --runs 2 --max-usd 0.5 --pay
sleep 1
python3 benchmark/edits.py /tmp/pages --groups 网络 --first 4 --runs 1 --max-usd 0.3 --pay
