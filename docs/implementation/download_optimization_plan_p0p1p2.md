# P0+P1+P2 下载优化实施计划

**日期：** 2025-11-04
**状态：** 准备实施

---

## 🔍 关键发现：代码已经在使用trade_date模式！

### 现有实现分析

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`

#### Line 294-309: DATE_BASED_TRADE_DAY_ITER 路径

```python
elif dt_key in DATE_BASED_TRADE_DAY_ITER:  # stock在此分组
    for day in _iter_trade_days(req.start_date, req.end_date):
        df = handler.download(
            data_type=dt_enum,
            trade_date=day,  # ✅ 已经在用trade_date全量下载！
        )
        if df is None or df.empty:
            continue  # ⚠️ 静默跳过
        dfs.append(df)
        day_dfs.append((day, df))
```

#### Line 447-511: 写入逻辑

```python
# 按交易日迭代
for _day, df_day in day_dfs:
    # 按symbol分组
    for sym, grp in df_day.groupby(sym_col):
        _merge_and_write_symbol(sym, grp)  # 写入
```

### ✅ 已经正确！

**下载方式：** ✅ 使用trade_date全量下载（1次API/天）
**写入方式：** ✅ 按symbol分组写入

### ❌ 问题在哪里？

#### 问题1：错误静默处理

```python
# Line 301-309
df = handler.download(trade_date=day)
if df is None or df.empty:
    continue  # ❌ 静默跳过，无日志
```

**后果：**
- 下载失败（限流/超时）返回None
- 整天数据丢失
- 无法追踪

#### 问题2：写入错误静默

```python
# Line 500-505
for fut in as_completed(futures):
    try:
        sym_done, rows_done = fut.result()
        total_rows += rows_done
    except Exception as exc:
        errors.append(f"write task failed: {exc}")  # ⚠️ 只记录到errors
        # 但errors可能被忽略
```

#### 问题3：无symbol级重试

- 整天下载失败 → 全部symbol丢失
- 单个symbol写入失败 → 该symbol丢失
- 无重试机制

---

## 🎯 P0+P1+P2 完整优化方案

### P0: 增强错误日志和告警

#### 修改点1：下载失败详细日志

```python
# Line 301-309
df = handler.download(trade_date=day)
if df is None or df.empty:
    # 新增：详细日志
    logger.error(f"🔴 [下载失败] {dt_key} 交易日 {day} 全量下载失败或返回空数据")
    errors.append(f"{dt_key}/{day}: 下载失败")
    continue
else:
    logger.info(f"✅ [下载成功] {dt_key} 交易日 {day}: {len(df)} 条记录")
```

#### 修改点2：写入失败记录失败symbol

```python
# Line 500-505
failed_symbols = []
for fut in as_completed(futures):
    try:
        sym_done, rows_done = fut.result()
        total_rows += rows_done
    except Exception as exc:
        sym_failed = futures[fut]
        failed_symbols.append(sym_failed)  # ✅ 记录失败symbol
        logger.error(f"❌ [写入失败] {sym_failed}: {exc}")
        errors.append(f"write {sym_failed} failed: {exc}")

# 写入完成后检查
if failed_symbols:
    logger.error(f"🔴 [汇总] 写入失败的股票 ({len(failed_symbols)}): {failed_symbols[:20]}")
```

### P1: symbol级重试机制

```python
# Line 479-511 完整重构
for _day, df_day in day_dfs:
    sym_col = "symbol" if "symbol" in df_day.columns else "ts_code"
    if not sym_col:
        errors.append("stock day frame missing symbol column")
        continue

    # 第一次尝试：并发写入
    failed_symbols = []
    succeeded_symbols = []

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(_write_task, str(sym), grp): str(sym)
            for sym, grp in df_day.groupby(sym_col)
        }
        for fut in as_completed(futures):
            try:
                sym_done, rows_done = fut.result()
                total_rows += rows_done
                succeeded_symbols.append(sym_done)
            except Exception as exc:
                sym_failed = futures[fut]
                failed_symbols.append(sym_failed)
                logger.error(f"❌ [写入失败] {sym_failed}: {exc}")

    # 重试失败的symbol（最多3次）
    if failed_symbols:
        logger.warning(f"⚠️ [重试] {len(failed_symbols)} 个失败的股票...")

        for retry_attempt in range(3):
            if not failed_symbols:
                break

            time.sleep(2 ** retry_attempt)  # 指数退避：2s, 4s, 8s

            retry_failed = []
            for sym in failed_symbols:
                try:
                    grp = df_day[df_day[sym_col] == sym]
                    rows = _merge_and_write_symbol(sym, grp)
                    total_rows += rows
                    succeeded_symbols.append(sym)
                    logger.info(f"✅ [重试成功] {sym} (尝试 {retry_attempt + 1})")
                except Exception as e:
                    retry_failed.append(sym)
                    logger.error(f"❌ [重试失败] {sym} (尝试 {retry_attempt + 1}): {e}")

            failed_symbols = retry_failed

    # 最终仍失败的symbol
    if failed_symbols:
        errors.append(f"{_day}: {len(failed_symbols)} 个股票写入失败: {failed_symbols[:10]}")
        logger.error(f"🔴 [最终失败] {_day}: {failed_symbols[:20]}")
```

### P2: 下载时symbol完整性验证 + 自动补全

```python
# Line 300-310 增强
for day in _iter_trade_days(req.start_date, req.end_date):
    df = handler.download(trade_date=day)

    if df is None or df.empty:
        logger.error(f"🔴 [下载失败] {dt_key} {day} 全量下载失败")
        errors.append(f"{dt_key}/{day}: 下载失败")
        continue

    # ✅ P2: 验证symbol完整性
    downloaded_symbols = df['symbol'].unique() if 'symbol' in df.columns else df['ts_code'].unique()
    downloaded_count = len(downloaded_symbols)

    # 获取应有的symbol数量（从stock_basic）
    expected_count = len(symbols) if symbols else 5500  # 大约数量

    # 检查完整性
    if downloaded_count < expected_count * 0.9:  # 少于90%
        missing_count = expected_count - downloaded_count
        logger.warning(
            f"⚠️ [数据不完整] {day}: 下载 {downloaded_count}/{expected_count} 个股票，"
            f"缺失 {missing_count} 个 ({missing_count/expected_count*100:.1f}%)"
        )

        # 如果缺失不多，尝试symbol级补全
        if missing_count <= 100 and symbols:
            logger.info(f"🔄 [自动补全] 尝试补全缺失的 {missing_count} 个股票...")

            downloaded_set = set(downloaded_symbols)
            expected_set = set(symbols)
            missing_symbols = expected_set - downloaded_set

            补全_dfs = []
            for sym in missing_symbols:
                try:
                    df_补全 = handler.download(
                        data_type=dt_enum,
                        symbol=sym,
                        start_date=day.replace('-', ''),
                        end_date=day.replace('-', '')
                    )
                    if df_补全 is not None and not df_补全.empty:
                        补全_dfs.append(df_补全)
                except Exception as e:
                    logger.debug(f"补全 {sym} 失败: {e}")

            if 补全_dfs:
                df_combined = pd.concat([df] + 补全_dfs, ignore_index=True)
                logger.info(f"✅ [补全成功] 补全了 {len(补全_dfs)} 个股票")
                df = df_combined  # 使用补全后的数据
    else:
        logger.info(f"✅ [数据完整] {day}: {downloaded_count} 个股票")

    dfs.append(df)
    day_dfs.append((day, df))
```

---

## 📋 实施计划

### P0: 增强日志（30分钟）
- [x] 下载失败详细日志
- [x] 写入失败记录symbol
- [x] 汇总统计

### P1: symbol级重试（1小时）
- [x] 写入失败symbol收集
- [x] 3次重试（指数退避）
- [x] 最终失败记录

### P2: 完整性验证+自动补全（2小时）
- [x] 下载后验证symbol数量
- [x] 缺失<100个时自动补全
- [x] 缺失>100个时告警

---

## 实施顺序

1. P0优化（立即）
2. 验证P0效果
3. P1优化（立即）
4. 验证P1效果
5. P2优化（立即）
6. 完整测试

---

开始实施！
