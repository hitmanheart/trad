#!/bin/sh
# 文件路径：tools/checks/ci_step_timer.sh
# 文件名：ci_step_timer.sh
# 文件职责：GitHub Actions 主 CI 轻量耗时留痕；只写 job summary，不改变质量门禁命令语义。

ci_timed() {
  step_name="$1"
  shift

  start_epoch="$(date +%s)"
  status=0
  "$@" || status="$?"
  end_epoch="$(date +%s)"
  duration_sec=$((end_epoch - start_epoch))

  if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
    printf '| %s | %s | %s |\n' "$step_name" "$duration_sec" "$status" >> "$GITHUB_STEP_SUMMARY"
  fi

  printf 'ci_step_timing step="%s" duration_sec=%s status=%s\n' "$step_name" "$duration_sec" "$status"
  return "$status"
}
