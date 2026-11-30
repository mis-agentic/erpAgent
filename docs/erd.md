# ERP 資料表

共 23 張表，分成三層。線條即資料庫外鍵；`alembic_version` 為 Alembic 版本表，未列出。完整欄位見 `src/erp_agent/database/tables.py` 與 `src/erp_agent/database/dataset_tables.py`。

## 匯入與血緣

```mermaid
erDiagram
    dataset_import_batches ||--o{ raw_customers : "raw rows"
    dataset_import_batches ||--o{ raw_vendors : "raw rows"
    dataset_import_batches ||--o{ raw_ar_journal_lines : "raw rows"
    dataset_import_batches ||--o{ raw_ap_journal_lines : "raw rows"
    dataset_import_batches ||--o{ counterparties : canonical
    dataset_import_batches ||--o{ accounting_journal_lines : canonical
    counterparties |o--o{ accounting_journal_lines : counterparty
    dataset_import_batches ||--o{ data_quality_quarantine : rejected
    dataset_import_batches ||--o{ dataset_mappings : "mapping used"
    dataset_import_batches ||--o{ source_row_links : "raw to scenario"
    dataset_import_batches ||--o{ dataset_versions : versions
    dataset_import_batches ||--o| dataset_current_source : current
```

## 模擬帳務與情境

```mermaid
erDiagram
    dataset_versions ||--o{ dataset_active_scenarios : active
    dataset_versions ||--o{ demo_scenario_documents : documents
    legal_entities ||--o{ demo_scenario_documents : entity
    accounting_journal_lines |o--o{ demo_scenario_documents : "derived from"
    demo_scenario_documents ||--o{ source_row_links : lineage
    legal_entities ||--o{ ar_invoices : owns
    legal_entities ||--o{ ap_invoices : owns
    ar_invoices |o--o{ payment_allocations : "AR target"
    ap_invoices |o--o{ payment_allocations : "AP target"
```

## 報表與稽核

```mermaid
erDiagram
    exposure_runs ||--o{ exposure_items : "monthly groups"
    legal_entities ||--o{ exposure_items : "entity dimension"
    exposure_runs |o--o{ audit_events : "optional reference"
    exposure_runs ||--o{ run_source_links : "documents used"
    demo_scenario_documents ||--o{ run_source_links : "used by"
```

報表可沿 `exposure_runs → run_source_links → demo_scenario_documents → source_row_links` 追回原始列，`accounting_journal_lines` 則保存正規化後的日記帳。付款配置透過生成欄位選擇 AR 或 AP 目標。複合外鍵要求付款的租戶、帳款 ID 與幣別一致。UUID 主鍵阻止重複寫入同一付款 identity。

## 帳號權限

| 帳號 | 權限 |
|---|---|
| `erp_read` | 讀取法人、AR/AP、付款配置、資料集版本與情境。不可讀 `raw_*` 與報表，連線為唯讀 REPEATABLE READ |
| `erp_app` | 讀取與新增報表、稽核與 `run_source_links`，不可讀寫帳務 |
| `erp_importer` | 匯入原始、正規化與情境資料，可更新批次與目前來源 |

權限由 `scripts/provision_mysql_roles.py` 設定，並由 `tests/mysql` 驗證。
