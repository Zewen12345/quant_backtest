# 任务清单（tasks.md）

> 依赖顺序执行；每完成一项勾选并提交验证结果。

## T1 基础设施

- [x] T1.1 `core/permissions.py`：`is_admin` / `require_admin_api` / `require_admin_page`
- [x] T1.2 新建 `apps/accounts`（`__init__.py`、`apps.py`、`admin.py`），注册到 `INSTALLED_APPS`

## T2 UserProfile 与登录校验

- [x] T2.1 `apps/accounts/models.py`：`UserProfile`（status/reject_reason/reviewed_at/reviewed_by + `ensure_for`）
- [x] T2.2 `makemigrations accounts` + `migrate`，确认 0001_initial 生成
- [x] T2.3 `apps/accounts/forms.py::ApprovedAuthenticationForm`（superuser 放行 / pending / rejected 提示）
- [x] T2.4 `core/views.py::login_view` 切换 form_class
- [x] T2.5 `templates/registration/login.html` 输出具体错误 + 注册入口

## T3 注册页

- [x] T3.1 `apps/accounts/views.py::register_view`（校验、建 User、建 pending profile、成功提示）
- [x] T3.2 `templates/registration/register.html`
- [x] T3.3 `core/middleware.py` 白名单加入 `/accounts/register/`
- [x] T3.4 `apps/accounts/urls.py` 注册/审核页面/审核接口路由；`config/urls.py` 挂载

## T4 管理员审核

- [x] T4.1 `review_page`（管理员专属页面）
- [x] T4.2 `api_users`（列表 + 状态/关键字筛选，排除 superuser）
- [x] T4.3 `api_user_approve` / `api_user_reject`（reason 必填）
- [x] T4.4 `api_users_batch`（approve/reject + reason）
- [x] T4.5 `templates/accounts/review.html`（表格、批量、驳回 Modal）

## T5 菜单与右上角

- [x] T5.1 `_sidebar.html`：缓存管理/系统设置/日志面板 `{% if user.is_superuser %}`；新增「用户审核管理」
- [x] T5.2 `base.html`：管理员显示审核入口；`dashboard.html` 系统设置快捷入口仅管理员

## T6 标的库归属

- [x] T6.1 `Symbol.owner` 字段 + 迁移
- [x] T6.2 `symbol_collection` POST / `symbol_import` 写入 owner
- [x] T6.3 `symbol_detail` / `symbol_favorite` 写权限校验（公共只读）
- [x] T6.4 `symbol_to_dict` 增加 owner_name / can_edit；`symbol_list.html` 归属列 + 按钮显隐

## T7 行情拉取限制

- [x] T7.1 `data_fetch` 限流（cache 滑窗 20 次/60s，超限 429）
- [x] T7.2 4 个 batch 接口加 `require_admin_api`

## T8 模拟盘隔离

- [x] T8.1 `apps/mock_trading/services/accounts.py::ensure_user_accounts`
- [x] T8.2 `views.dashboard_view` 按 owner 过滤 + 首次建户
- [x] T8.3 `api_views.mock_dashboard` / `nav_curves` / `reset_circuit_breaker` / `_resolve_account` 按 owner 过滤

## T9 选股策略 / 选股池隔离

- [x] T9.1 `stock_filter/api_views.py` 全量归属过滤 + 创建写 owner
- [x] T9.2 `stock_filter/views.py` 列表/详情过滤
- [x] T9.3 `daily_pool/views.py` 详情归属校验、回测链接映射按用户、策略下拉按用户

## T10 管理员专属页面收口

- [x] T10.1 `system_setting/views.py` 两页加管理员校验
- [x] T10.2 `data_source/views.py::cache_view` + cache/batch API 加管理员校验

## T11 验证

- [x] T11.1 `python manage.py check` 通过（0 issues）
- [x] T11.2 `apps/accounts/tests.py`：18 个用例全绿（注册/审核/登录/权限/隔离/菜单）
- [x] T11.3 页面渲染验证：注册页、审核页、首页菜单（Django test Client 实测 200/403）
- [x] T11.4 汇总变更与遗留风险给用户
