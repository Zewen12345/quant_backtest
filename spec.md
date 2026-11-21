# 带管理员审核的注册登录模块 · 实施规格（Spec）

## 1. 目标

在现有 Django 3.2 + Jinja2 量化平台上，基于 Django `auth.User` 增加「注册 → 等待审核 → 管理员审核 → 登录」的完整闭环，并把既有业务模块的数据隔离补全到「按 owner 过滤」的强制状态。

技术要求全部来自用户输入，逐条对应见第 3 节。

---

## 2. 现状勘察结论（已确认）

| 位置 | 现状 | 缺口 |
| --- | --- | --- |
| [core/views.py](file:///e:/work/managecode/quant_backtest/core/views.py#L15-L21) | `resolve_owner(user)` 已存在 | 无需改动，直接复用 |
| [core/views.py](file:///e:/work/managecode/quant_backtest/core/views.py) `login_view` | 直接用 `auth_views.LoginView` + `AuthenticationForm` | 无审核状态校验 |
| [core/middleware.py](file:///e:/work/managecode/quant_backtest/core/middleware.py#L19-L26) | `RequireLoginMiddleware` 白名单 | 缺 `/accounts/register/` |
| [templates/partials/_sidebar.html](file:///e:/work/managecode/quant_backtest/templates/partials/_sidebar.html) | 菜单全量展示 | 无权限判断 |
| [templates/base.html](file:///e:/work/managecode/quant_backtest/templates/base.html#L41-L45) | 右上角已展示用户名 + 管理员星标 | 已满足要求 7，仅补审核入口链接 |
| [apps/data_source/models.py](file:///e:/work/managecode/quant_backtest/apps/data_source/models.py#L15-L71) `Symbol` | 无 owner，`unique_together=(code, market)` | 缺「公共/自建」归属 |
| [apps/data_source/api_views.py](file:///e:/work/managecode/quant_backtest/apps/data_source/api_views.py#L596-L686) | `data_fetch` 无限制；批量拉取/取消/详情对所有人开放 | 缺单标的限制、限流、批量封禁 |
| [apps/backtest_engine/api_views.py](file:///e:/work/managecode/quant_backtest/apps/backtest_engine/api_views.py#L61-L72) | 列表/详情/取消/删除均已按 owner 隔离 | 已满足，无需改动 |
| [apps/strategy_manage/api_views.py](file:///e:/work/managecode/quant_backtest/apps/strategy_manage/api_views.py#L57-L64) | 策略 CRUD 已按 owner 隔离 | 已满足 |
| [apps/stock_filter/models.py](file:///e:/work/managecode/quant_backtest/apps/stock_filter/models.py#L75-L78) | `StockSelectStrategy.owner` 已存在 | `api_views.py`/`views.py` 完全未过滤 |
| [apps/daily_pool/api_views.py](file:///e:/work/managecode/quant_backtest/apps/daily_pool/api_views.py#L46) | 列表已过滤 `owner=user OR owner is null` | 详情页/回测链接映射未过滤 |
| [apps/mock_trading/models.py](file:///e:/work/managecode/quant_backtest/apps/mock_trading/models.py#L78-L83) | `VirtualAccount.owner` 已存在 | 全部视图/接口**未过滤**，所有用户共用账户 |
| [apps/system_setting/views.py](file:///e:/work/managecode/quant_backtest/apps/system_setting/views.py)、[apps/data_source/views.py](file:///e:/work/managecode/quant_backtest/apps/data_source/views.py#L106-L122) `cache_view` | 无管理员校验 | 普通用户可直接访问 URL |

`long_term_pool` / `bias_pool` 的池是**全局季度池**（无 owner、由 Celery Beat 生成），本次不改造为按用户隔离，保持只读共享。

---

## 3. 需求 → 实现映射

### R1 UserProfile 扩展表

新建 app `apps/accounts`：

- `apps/accounts/models.py`
  - `UserProfile`：`user = OneToOneField(settings.AUTH_USER_MODEL, related_name="profile")`、`status`（`pending`/`active`/`rejected`，默认 `pending`）、`reject_reason`（CharField 255, blank）、`reviewed_at`（DateTime, null）、`reviewed_by`（FK User, null, SET_NULL）、`created_at`/`updated_at`。
  - `UserProfile.STATUS_*` 常量 + `get_status_display` 自动生成。
  - `classmethod ensure_for(user)`：无 profile 时创建（默认 `active`，用于兼容改造前已存在的老账号）；注册流程显式创建 `pending`。
  - `property login_denied_message`：pending → 「账号正在等待管理员审核，暂时无法登录」；rejected → 「账号审核未通过：{reject_reason}」。
- `apps/accounts/apps.py` + `__init__.py`，在 `config/settings.py` 的 `INSTALLED_APPS` 追加 `apps.accounts.apps.AccountsConfig`。
- `apps/accounts/admin.py`（可选但保留）：注册 `UserProfile` 到 Django admin，便于兜底。
- 迁移：`apps/accounts/migrations/0001_initial.py`（由 `makemigrations` 生成）。

### R2 登录校验

- 新增 `apps/accounts/forms.py::ApprovedAuthenticationForm(AuthenticationForm)`，覆写 `confirm_login_allowed(user)`：
  1. `is_superuser` → 直接放行（不受审核状态限制）；
  2. `UserProfile.ensure_for(user)` 取 profile；
  3. `pending` → `ValidationError("账号正在等待管理员审核，暂时无法登录")`；
  4. `rejected` → `ValidationError("账号审核未通过：<驳回理由>")`；
  5. `active` → 放行。
- [core/views.py](file:///e:/work/managecode/quant_backtest/core/views.py) `login_view` 的 `form_class` 换成 `ApprovedAuthenticationForm`（延迟 import 避免循环）。
- [templates/registration/login.html](file:///e:/work/managecode/quant_backtest/templates/registration/login.html)：把固定「用户名或密码错误」改为遍历 `form.errors` 输出具体提示；新增「还没有账号？立即注册」链接。

### R3 管理员审核页

- 页面：`/accounts/review/` → `apps/accounts/views.py::review_page`，模板 `templates/accounts/review.html`。
- 接口（均管理员专属，非管理员 `40300/403`）：
  - `GET /api/accounts/users/?status=&search=` → 列表（username、date_joined、status、status_label、reject_reason、last_login）
  - `POST /api/accounts/users/<id>/approve/`
  - `POST /api/accounts/users/<id>/reject/`（body `{"reason": "..."}`，必填）
  - `POST /api/accounts/users/batch/`（body `{"action":"approve|reject","user_ids":[...],"reason":"..."}`）
- 列表只含 `is_superuser=False` 的账号；支持批量勾选。

### R4 / R6 数据隔离

1. **Symbol 归属**
   - `Symbol` 新增 `owner = ForeignKey(User, null=True, blank=True, related_name="symbols", db_index=True)`；`owner is None` = 公共标的。
   - 新建/CSV 导入：普通用户写入 `owner=request.user`；管理员写入 `owner=None`。
   - 删除、收藏（唯一两个写接口）增加 `_ensure_symbol_writable(symbol, user)`：公共标的普通用户只读（`40301/403`）。
   - `symbol_to_dict` 增加 `owner_name`、`can_edit` 字段；`symbol_list.html` 增加「归属」列，非可编辑行隐藏删除/收藏按钮。
   - 迁移：`apps/data_source/migrations/000X_symbol_owner.py`。
2. **行情拉取**
   - `data_fetch`：普通用户加限流，`_check_fetch_rate_limit(request)` 基于 `django.core.cache`（默认 LocMem）滑窗 60s / 20 次，超限抛 `42900/429`「拉取过于频繁，请稍后再试」。管理员不限。
   - `batch_fetch_create` / `batch_fetch_detail` / `batch_fetch_latest` / `batch_fetch_cancel`：`require_admin_api` 装饰器（普通用户 403「全局批量拉取仅管理员可用」）。
3. **任务队列**：`BacktestRun` 已隔离（列表 `owner` 过滤、`_get_run`、取消/删除校验），不重复改动；前端任务队列页仅调用上述接口。
4. **模拟盘**
   - 新增 `apps/mock_trading/services/accounts.py::ensure_user_accounts(user)`：非管理员首次访问时按 `band/long/bias` 建三个 `owner=user` 账户（`get_or_create`，初始资金沿用 `INITIAL_CAPITAL_DEFAULT`）。
   - `views.dashboard_view`、`api_views.mock_dashboard`、`nav_curves`、`reset_circuit_breaker`、`_resolve_account` 统一走 `_accounts_qs(request.user)`：普通用户 `filter(owner=user)`，管理员全部。
   - 未登录不会进入（中间件已强制登录）。
   - 说明：Celery Beat 的自动调仓/净值快照按账户执行，历史 `owner is None` 的系统账户继续被定期任务驱动；新用户的独立账户只由本人手动买卖，互不影响资金。
5. **策略 / 选股池**
   - `strategy_manage`：已隔离，不改。
   - `stock_filter/api_views.py`：所有 `StockSelectStrategy` 读写改为 `_strategy_qs(user)` = `Q(builtin=True) | Q(owner=user)`；创建写 `owner=resolve_owner(request.user)`；详情/改/删/规则操作先做归属校验（builtin 保持只读）。
   - `stock_filter/views.py`：列表页、详情页同样过滤；详情页 `get_object_or_404(_strategy_qs(user), pk=pk)`。
   - `daily_pool/views.py`：`pool_detail_page` 增加归属校验（`owner is None` 视为系统池，所有人可读）；`_build_backtest_link_map(user)` 只取当前用户（管理员不限）的成功回测；详情页「回测本池」下拉 `Strategy.objects.filter(owner=user or all, is_active=True)`。
   - `daily_pool/api_views.py` 列表保持 `owner=user OR owner is null`（系统生成的每日池是共享数据，改动会导致所有人看不到当日池）。

### R5 侧边菜单权限

[templates/partials/_sidebar.html](file:///e:/work/managecode/quant_backtest/templates/partials/_sidebar.html)：

- 「缓存管理」移入 `{% if user.is_superuser %}` 区块，与「系统设置」「日志面板」一起仅管理员渲染。
- 「系统」分组新增管理员项「用户审核管理」→ `url('user_review')`。
- 普通用户可见菜单保持需求列出的 11 项不变。

### R7 页面

- `/accounts/register/` → `templates/registration/register.html`（Bootstrap 风格对齐 login.html：用户名 / 邮箱（可选）/ 密码 / 确认密码）。
- `/accounts/review/` → `templates/accounts/review.html`（状态筛选 + 搜索 + 表格 + 批量操作 + 驳回原因 Bootstrap Modal）。
- 右上角用户名沿用 base.html；管理员额外显示「用户审核」快捷链接。

### R8 注册结果提示

- 注册成功：`render` 同一页面并置 `success_message = "注册成功，等待管理员审核"`，显示绿色提示 + 「返回登录」按钮；不自动登录。
- 账号密码写入 `User`（`is_active=True`，登录拦截由 profile 状态完成，便于审核通过后立即生效）。

---

## 4. 权限工具

新增 `core/permissions.py`：

```python
def is_admin(user):  # is_authenticated and is_superuser
def require_admin_api(view):  # 非管理员抛 BusinessError("仅管理员可操作", code=40300, status=403)
def require_admin_page(view):  # 非管理员 raise PermissionDenied
```

应用于：`apps/accounts` 审核页/接口、`apps/system_setting/views.py`（config/log）、`apps/data_source/views.py::cache_view`、`apps/data_source/api_views.py` 的 5 个 cache 接口 + 4 个 batch 接口。

---

## 5. 变更文件清单（预计）

新增：

- `apps/accounts/{__init__,apps,models,forms,views,urls,admin,tests}.py`
- `apps/accounts/migrations/0001_initial.py`
- `core/permissions.py`
- `apps/mock_trading/services/accounts.py`
- `apps/data_source/migrations/000X_symbol_owner.py`
- `templates/registration/register.html`
- `templates/accounts/review.html`

修改：

- `config/settings.py`（INSTALLED_APPS）
- `config/urls.py`（挂载 accounts 路由）
- `core/middleware.py`（注册页白名单）
- `core/views.py`（登录表单类）
- `templates/registration/login.html`（错误提示 + 注册链接）
- `templates/partials/_sidebar.html`（权限菜单）
- `templates/base.html`（管理员审核入口）
- `apps/data_source/models.py` / `api_views.py` / `services/serializers.py` / `views.py` / `templates/data_source/symbol_list.html`
- `apps/stock_filter/api_views.py` / `views.py`
- `apps/daily_pool/views.py`
- `apps/mock_trading/views.py` / `api_views.py`
- `apps/system_setting/views.py`

---

## 6. 验证方案

1. `python manage.py makemigrations accounts data_source && python manage.py migrate`
2. `python manage.py check`
3. `python manage.py test apps.accounts -v 2`（新增测试覆盖）：
   - 注册 → 用户存在且 profile=`pending`
   - pending 用户登录 → 302 未跳转首页，页面含「等待管理员审核」
   - 管理员驳回 → 登录提示含驳回理由
   - 管理员通过 → 登录成功，首页 200
   - 超级用户未审核也可登录
   - 普通用户请求审核接口 → 403；请求 `api/users` 列表 → 403
   - 普通用户批量拉取 → 403；`batch_fetch_latest` → 403
   - 普通用户 A 无法访问 B 的 Strategy / StockSelectStrategy / BacktestRun / VirtualAccount（列表为空、详情 404）
   - 普通用户删除公共标的 → 403；删除自建标的 → 成功
   - 侧边栏渲染：普通用户无「缓存管理/系统设置/日志面板/用户审核管理」，管理员有
4. 浏览器实测（开发服务器）：注册 → 管理员审核页通过 → 登录 → 菜单检查。

---

## 7. 已确认的取舍

1. 改造前的存量普通账号（无 profile）首次登录时自动补 `active` profile，避免全体被锁在门外。
2. `owner is None` 的每日选股池、长线池、BIAS 池视为系统共享数据（只读），不做用户级隔离；用户自建的选股策略/策略/回测/模拟盘账户严格隔离。
3. 模拟盘新用户账户初始资金固定 10 万/池，与管理员历史账户互不影响；Beat 定时任务继续驱动历史 `owner is None` 账户。
4. 注册页不引入验证码，仅做用户名唯一 + 密码规则校验（沿用 `AUTH_PASSWORD_VALIDATORS`）。
