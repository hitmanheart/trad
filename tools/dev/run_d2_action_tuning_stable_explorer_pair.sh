#!/usr/bin/env bash
# 文件路径：tools/dev/run_d2_action_tuning_stable_explorer_pair.sh
# 文件名：run_d2_action_tuning_stable_explorer_pair.sh
# 文件职责：
# - 按 stable / explorer 两对 control+tune 顺序执行 D2-action 正式对照；
# - tune 组自动复用 control 组选股结果，减少变量混读；
# - 每轮 formal 后自动执行正式 plan export + offline_eval，并把关键结果写入 summary。

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

TS="${PAIR_TAG:-$(date +%Y%m%d_%H%M%S)}"
OUT_DIR="runtime_data/tmp/d2_action_tuning_pair_${TS}"
mkdir -p "$OUT_DIR"

SCHEDULE_PATH="${SCHEDULE_PATH:-config/training_schedule_d2_action_tuning_stable_explorer.json}"
AS_OF_DATE="${AS_OF_DATE:-2026-03-13}"
RUN_SMOKE="${RUN_SMOKE:-0}"
DRY_RUN="${DRY_RUN:-0}"

LOG_PATH="$OUT_DIR/pair.log"
STATE_PATH="$OUT_DIR/state.env"
SUMMARY_PATH="$OUT_DIR/summary.txt"
PAIR_WAIT_POLL_SECONDS_SHORT="${PAIR_WAIT_POLL_SECONDS_SHORT:-15}"
PAIR_WAIT_POLL_SECONDS_LONG="${PAIR_WAIT_POLL_SECONDS_LONG:-30}"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG_PATH" >&2
}

run_cmd() {
  if [[ "$DRY_RUN" == "1" ]]; then
    log "DRY_RUN: $*"
    return 0
  fi
  "$@"
}

append_summary() {
  {
    printf '\n===== %s =====\n' "$1"
    shift
    "$@"
  } >>"$SUMMARY_PATH" 2>&1
}

extract_batch_id_from_stdout() {
  local path="$1"
  python3 - "$path" <<'PY'
import re, sys
from pathlib import Path

text = Path(sys.argv[1]).read_text(encoding="utf-8", errors="ignore")
matches = re.findall(r'"batch_id"\s*:\s*"([0-9a-f]{12})"', text)
if matches:
    print(matches[-1])
PY
}

extract_run_id_from_batch() {
  local batch_id="$1"
  local trader_type="$2"
  python3 - "$batch_id" "$trader_type" <<'PY'
import json, sys
from pathlib import Path

batch_id, trader_type = sys.argv[1:3]
p = Path("runtime_data/tmp/rl_training_batch") / f"{batch_id}.json"
obj = json.loads(p.read_text(encoding="utf-8"))
node = ((obj.get("results_by_trader_type") or {}).get(trader_type) or {}).get("result") or {}
print(str(node.get("run_id") or ""))
PY
}

wait_batch_finished() {
  local batch_id="$1"
  local label="$2"
  local poll_count=0
  while true; do
    local status
    status="$(python3 - "$batch_id" <<'PY'
import json, sys
from pathlib import Path
bid = sys.argv[1]
p = Path("runtime_data/tmp/rl_training_batch") / f"{bid}.json"
if not p.exists():
    print("missing")
else:
    obj = json.loads(p.read_text(encoding="utf-8"))
    print(str(obj.get("status") or "unknown"))
PY
)"
    status="$(printf '%s' "$status" | tr -d '\r\n')"
    if [[ "$status" == "finished" ]]; then
      log "${label} 已完成，batch_id=${batch_id}"
      return 0
    fi
    poll_count=$((poll_count + 1))
    local sleep_seconds="$PAIR_WAIT_POLL_SECONDS_SHORT"
    if [[ "$poll_count" -gt 20 ]]; then
      sleep_seconds="$PAIR_WAIT_POLL_SECONDS_LONG"
    fi
    log "${label} 等待中：status=${status}，batch_id=${batch_id}，${sleep_seconds}s 后重试"
    sleep "$sleep_seconds"
  done
}

run_formal_batch() {
  local label="$1"
  local trader_types="$2"
  local reuse_map="${3:-}"
  local compare_baseline_map="${4:-}"
  local stdout_path="$OUT_DIR/${label}.stdout"
  local cmd="python tools/run_rl_training_from_schedule.py --schedule-path ${SCHEDULE_PATH} --trader-types ${trader_types} --mode formal --device cpu --as-of-date ${AS_OF_DATE}"
  if [[ -n "$reuse_map" ]]; then
    cmd="${cmd} --reuse-selection-from-run-id ${reuse_map}"
  fi
  if [[ -n "$compare_baseline_map" ]]; then
    cmd="${cmd} --compare-baseline-run-id ${compare_baseline_map}"
  fi
  log "开始 ${label}"
  run_cmd docker compose exec -T scheduler_iofast sh -lc "$cmd" >"$stdout_path" 2>&1
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "dryrun_${label}"
    return 0
  fi
  local batch_id
  batch_id="$(extract_batch_id_from_stdout "$stdout_path" | tail -n 1 | tr -d '\r\n' || true)"
  if [[ -z "${batch_id}" ]]; then
    log "${label} 失败：拿不到 batch_id"
    return 1
  fi
  wait_batch_finished "$batch_id" "$label"
  printf '%s=%s\n' "${label}_batch_id" "$batch_id" >>"$STATE_PATH"
  echo "$batch_id"
}

run_eval_chain() {
  local label="$1"
  log "开始 ${label} 正式读板"
  run_cmd docker compose exec -T app sh -lc "python tools/run_trader_plan_export_once.py --as-of-date ${AS_OF_DATE} --plan-mode force_regenerate" >>"$OUT_DIR/${label}.eval.stdout" 2>&1
  run_cmd docker compose exec -T app sh -lc "python tools/run_weekend_offline_eval_once.py" >>"$OUT_DIR/${label}.eval.stdout" 2>&1
  log "${label} 正式读板完成"
}

snapshot_eval_artifacts() {
  local label="$1"
  if [[ "$DRY_RUN" == "1" ]]; then
    return 0
  fi
  cp "runtime_data/trading_plan_offline_eval_last.json" "$OUT_DIR/${label}.offline_eval_last.json"
  cp "runtime_data/promotion_evidence_last.json" "$OUT_DIR/${label}.promotion_evidence_last.json"
}

snapshot_eval_summary() {
  local label="$1"
  snapshot_eval_artifacts "$label"
  append_summary "${label}.batch_summary" python3 tools/show_rl_training_batch_summary.py --batch "runtime_data/tmp/rl_training_batch/$2.json"
  append_summary "${label}.offline_eval" python3 - <<'PY'
import json
from pathlib import Path

for path_str in [
    "runtime_data/trading_plan_offline_eval_last.json",
    "runtime_data/promotion_evidence_last.json",
]:
    p = Path(path_str)
    print(f"[{path_str}]")
    if not p.exists():
        print("missing")
        continue
    obj = json.loads(p.read_text(encoding="utf-8"))
    print(json.dumps(obj, ensure_ascii=False, indent=2)[:8000])
PY
}

run_pair() {
  local pair_label="$1"
  local control_trader="$2"
  local tune_trader="$3"

  local control_batch
  control_batch="$(run_formal_batch "${pair_label}_control" "${control_trader}")"
  local control_run_id=""
  if [[ "$DRY_RUN" == "1" ]]; then
    control_run_id="dryrun_${pair_label}_control"
  else
    control_run_id="$(extract_run_id_from_batch "$control_batch" "$control_trader" | tr -d '\r\n')"
  fi
  if [[ -z "$control_run_id" ]]; then
    log "${pair_label}_control 失败：拿不到 control run_id，无法继续 tune 对照"
    return 1
  fi
  printf '%s=%s\n' "${pair_label}_control_run_id" "${control_run_id}" >>"$STATE_PATH"
  run_eval_chain "${pair_label}_control"
  if [[ "$DRY_RUN" != "1" ]]; then
    snapshot_eval_summary "${pair_label}_control" "$control_batch"
  fi

  local reuse_map="${tune_trader}=${control_run_id}"
  local compare_baseline_map="${tune_trader}=${control_run_id}"
  local tune_batch
  tune_batch="$(run_formal_batch "${pair_label}_tune" "${tune_trader}" "${reuse_map}" "${compare_baseline_map}")"
  run_eval_chain "${pair_label}_tune"
  if [[ "$DRY_RUN" != "1" ]]; then
    snapshot_eval_summary "${pair_label}_tune" "$tune_batch"
  fi
}

{
  echo "D2-action stable/explorer pair run"
  echo "started_at=$(date '+%Y-%m-%d %H:%M:%S')"
  echo "schedule_path=${SCHEDULE_PATH}"
  echo "as_of_date=${AS_OF_DATE}"
  echo "run_smoke=${RUN_SMOKE}"
  echo "dry_run=${DRY_RUN}"
} >"$SUMMARY_PATH"

log "pair-run 开始；输出目录=${OUT_DIR}"

if [[ "$RUN_SMOKE" == "1" ]]; then
  log "开始 smoke 预热"
  run_cmd docker compose exec -T scheduler sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path ${SCHEDULE_PATH} --trader-types stable_d2_cont_control,stable_d2_cont_tune_v1,explorer_d2_cont_control,explorer_d2_cont_tune_v1 --mode smoke --device cpu --as-of-date ${AS_OF_DATE}" >"$OUT_DIR/smoke.stdout" 2>&1
  log "smoke 预热结束"
fi

run_pair "stable" "stable_d2_cont_control" "stable_d2_cont_tune_v1"
run_pair "explorer" "explorer_d2_cont_control" "explorer_d2_cont_tune_v1"

if [[ "$DRY_RUN" != "1" ]]; then
  python3 tools/write_d2_action_pair_closure_report.py --pair-dir "$OUT_DIR" >>"$LOG_PATH" 2>&1
fi

log "pair-run 全部完成"
{
  echo
  echo "finished_at=$(date '+%Y-%m-%d %H:%M:%S')"
  echo "log_path=${LOG_PATH}"
  echo "summary_path=${SUMMARY_PATH}"
  echo "state_path=${STATE_PATH}"
  echo "closure_report_path=${OUT_DIR}/closure_report.md"
} >>"$SUMMARY_PATH"
