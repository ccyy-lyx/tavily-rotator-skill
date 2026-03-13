# tavily-rotator-skill

一个基于 **Tavily Search API** 的“多 Key 轮询搜索”小工具（Skill/脚本）。

核心目标：当你有多个 Tavily API Key 时，通过**轮询（round-robin）**来分摊请求压力，并在遇到 **429 限流 / 5xx 服务端错误 / 网络异常** 时自动切换到下一个 Key 重试，降低因为速率过快导致的失败概率。

> 默认输出：JSON

---

## 功能特性

- 调用 Tavily Search API：`POST https://api.tavily.com/search`
- 多 Key 轮询：按顺序使用多个 Key，自动记录上次使用位置
- 自动重试与退避：
  - **429**：指数退避（并优先尊重 `Retry-After`）
  - **5xx**：自动换 Key 重试
  - **网络错误**：自动换 Key 重试
- 输出格式：
  - 默认 **JSON**（便于程序处理）
  - `--format md` 输出 Markdown 列表（便于直接贴到文档/聊天）
- `--dry-run`：不发请求，只打印将要发送的 payload（会 mask api_key）

---

## 目录结构

```text
tavily-rotator-skill/
├── SKILL.md
├── README.md
├── tavily                  # 可执行入口（bash wrapper）
└── scripts/
    └── tavily_rotator.py   # 核心实现（Python3 标准库）
```

---

## 安装 / 使用

### 1）准备 API Keys（推荐：keys.json）

把多个 Key 放到本机配置文件（**不要提交到仓库**）：

- 路径：`~/.config/tavily-rotator-skill/keys.json`
- 格式（推荐）：

```json
{
  "api_keys": ["tvly-xxx", "tvly-yyy", "tvly-zzz"]
}
```

也兼容“裸数组”格式：

```json
["tvly-xxx", "tvly-yyy"]
```

> 读取优先级：先读 `keys.json`，如果你设置了 `TAVILY_API_KEYS` 环境变量，则会覆盖（可用于临时切换 Key 列表）。

### 2）运行搜索（默认 JSON 输出）

在仓库目录执行：

```bash
./tavily --query "OpenClaw 是什么" \
  --max-results 5 \
  --search-depth basic \
  --include-answer false \
  --include-raw-content false
```

输出 Markdown：

```bash
./tavily --query "vector database" --format md
```

只看将要发送的请求（不实际调用 Tavily）：

```bash
./tavily --query "test" --dry-run
```

---

## 参数说明

- `--query`（必填）：搜索关键词
- `--max-results`：最大返回条数（默认 5）
- `--search-depth`：`basic` 或 `advanced`
- `--include-answer`：是否让 Tavily 返回 answer（true/false）
- `--include-raw-content`：是否包含 raw_content（true/false）
- `--format`：`json`（默认）或 `md`
- `--timeout`：请求超时时间（秒，默认 30）
- `--dry-run`：不发请求，仅打印 payload（会隐藏 api_key）

---

## 轮询状态（state）

为了实现“跨进程/跨次运行的轮询”，脚本会把 last_index 写到：

- `~/.cache/tavily-rotator-skill/state.json`

每次尝试（包括失败）都会把索引推进到下一个 Key，避免一直卡在某个坏 Key 上。

---

## 失败与重试策略

- 最多尝试次数 = Key 的数量（每次换一个 Key）
- 遇到以下情况会自动切 Key 重试：
  - HTTP 429（限流）
  - HTTP 5xx
  - 网络异常（超时/DNS/TLS/连接中断等）

429 时：
- 如果响应头里有 `Retry-After` 且可解析，会优先按它 sleep
- 否则用指数退避：1s、2s、4s…

---

## 常见问题

### 1）提示没有 API key

请创建：`~/.config/tavily-rotator-skill/keys.json`，或者临时设置：

```bash
export TAVILY_API_KEYS='tvly-xxx,tvly-yyy'
```

> `--dry-run` 在没有 key 时也可以正常使用。

### 2）401/403

Key 失效、权限不足或账号套餐限制。把坏 key 从列表里删掉。

### 3）一直 429

说明所有 key 的额度/速率都顶满了。可以：
- 降低调用频率
- 增加 key 数量
- 等待配额恢复

---

## 安全建议

- **不要**把 keys.json 提交到 git
- 建议把 keys 放在用户目录配置（本项目默认就是这样设计的）

---

## License

按你仓库的实际 License 为准（如需我补一个 MIT/Apache2，也可以说一声）。
