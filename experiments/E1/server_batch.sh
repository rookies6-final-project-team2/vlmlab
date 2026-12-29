# experiments/E1/server_batch.sh - GPU 서버에서 E1 모델 4개를 차례로 띄우고 내린다(run_batch.py 와 짝).
# 시작 조건: ~/e1_go 파일이 있거나, vlm-e0* 컨테이너를 한 번 본 뒤 3분간 팀 컨테이너 말고 아무것도 없을 때.
# 다른 실험의 컨테이너는 내리지 않는다. 내리는 것은 vlm-e1-* 뿐이다. GPU 는 5080 UUID 만.
D=~/bin/docker
G=GPU-69ff16c5-6279-eea8-570c-67d744a86679
IMG=vllm/vllm-openai@sha256:626d4b152473e627bf5e90e91e4e37a654e9e3701c27926e89acec55a6cc3c56
say() { echo "$(date +%T) $*"; }
others() { $D ps --format '{{.Names}}' | grep -v -e '^team2-' -e '^vlm-e1-'; }
seen=0; quiet=0
say "대기 시작"
while true; do
  o=$(others)
  case "$o" in *vlm-e0*) seen=1;; esac
  if [ -z "$o" ]; then quiet=$((quiet+1)); else quiet=0; fi
  [ -z "$o" ] && [ -f ~/e1_go ] && break
  [ "$seen" = 1 ] && [ "$quiet" -ge 12 ] && break
  sleep 15
done
run() {  # 이름 가중치폴더 limit [추가옵션...]
  n=$1; w=$2; lim=$3; shift 3; c=vlm-e1-$n
  say "$n 기동"
  $D rm -f $c >/dev/null 2>&1
  $D run -d --name $c --device nvidia.com/gpu=$G --ipc=host -e HF_HUB_OFFLINE=1 -p 127.0.0.1:8010:8000 \
    -v ~/vlm_e4/models/$w:/models/$w:ro $IMG /models/$w --served-model-name $n --dtype bfloat16 \
    --max-model-len 16384 --gpu-memory-utilization 0.90 --limit-mm-per-prompt "$lim" "$@" >/dev/null || { say "$n 기동 실패"; return; }
  nohup nvidia-smi -i $G --query-gpu=timestamp,memory.used --format=csv -l 1 > ~/e1_vram_${n}_v03.csv 2>/dev/null &
  v=$!
  for i in $(seq 1 270); do   # 완료 신호를 최대 45분 기다림
    $D logs $c 2>&1 | grep -q 'POST /v1/chat/completions HTTP/1.1" 404' && { say "$n 완료 신호"; break; }
    [ "$($D inspect -f '{{.State.Running}}' $c)" = true ] || { say "$n 컨테이너 종료됨"; break; }
    sleep 10
  done
  kill $v 2>/dev/null
  $D logs $c > ~/e1_log_${n}_v03.txt 2>&1
  $D rm -f $c >/dev/null
  say "$n 내림, 피크 $(tail -n +2 ~/e1_vram_${n}_v03.csv | awk -F', ' '{print $2+0}' | sort -n | tail -1) MiB"
}
IMGS='{"image":16,"video":0}'
run qwen3-vl-4b Qwen3-VL-4B-Instruct "$IMGS"
run qwen3.5-4b Qwen3.5-4B "$IMGS" --max-num-seqs 128
run qwen2.5-vl-3b Qwen2.5-VL-3B-Instruct "$IMGS"
run gemma-4-e2b gemma-4-E2B-it '{"image":16,"video":0,"audio":0}'
rm -f ~/e1_go
say "전체 종료"
