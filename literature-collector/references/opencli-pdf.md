# 用 OpenCLIApp 下载机构全文

下载前查看所在学校或研究单位及数据库平台的规定，确认是否允许自动下载及适用的频率和数量限制。遇到下载频率超限、账号冻结或访问被限制的提示时，暂停该平台的下载。 [下载风险说明](https://github.com/Doctors-of-Chaos/literature-collector#文献下载注意事项)

公开 PDF 实测组合为 OpenCLIApp `0.1.38`（自带 `opencli` `1.8.6`）和 Browser Bridge `1.0.27`。首次接入图书馆后先下载一篇，确认 PDF 能打开并读到正文。

1. 安装并打开 OpenCLIApp，使用它配套的 `opencli` 命令。在要访问图书馆的 Chrome 用户配置中，单独安装商店里名为「OpenCLI」的 Browser Bridge 扩展。运行 `opencli doctor`，确认输出含 `Extension: connected`。附带的保存脚本需要 Python 3；若 bridge 不可用，停止浏览器路径并报告缺项，不要另行启动独立浏览器或导出 cookie。 [官方 App 下载](https://opencli.info/download/) · [GitHub 安装包镜像](https://github.com/jackwener/opencli-website/releases/latest) · [Chrome 扩展](https://chromewebstore.google.com/detail/opencli/ildkmabpimmkaediidaifkhjpohdnifk)
2. 通过自己的图书馆入口在 Chrome 中进入出版社的**论文正文页面**。需要登录或验证码时，由用户在 Chrome 中完成。多套 Chrome 用户配置同时连接时，按本机 `opencli profile --help` 选择刚登录图书馆的那套。
3. 接入标签页并核对页面：
   - **用户已打开目标论文页**：切到该 HTML 标签页后用 `bind` 接手；完成后用 `unbind` 解除接手，保留用户标签页。
   - **需新建独立会话打开**：使用 `opencli browser paper open "<真实论文URL>" --window background` 打开；完成后用 `opencli browser paper close` 释放自建会话。

   ```bash
   opencli browser paper bind
   opencli browser paper state
   ```

   根据页面显示核对题名，并从 PDF 按钮或链接取得实际地址；若是代理改写过的地址，保留其主机名和签名查询参数，不要改回裸出版商域名。临时签名链接仅用于本次下载，结果清单使用 DOI 或论文页面链接。

4. 若 PDF 地址与正文页面同源，在技能目录运行以下命令（或改传脚本的绝对路径）。将 `PDF_URL` 设为页面取得的真实地址，将输出位置换成目标路径。脚本借用当前标签会话读取 PDF，字节不回显到 Agent 上下文，只输出包含路径、字节数和 `has_eof` 校验标志的 JSON。默认拒绝覆盖已有文件；如需覆盖可加 `--overwrite`，大文件或慢网络可用 `--timeout <秒>` 调大超时（默认 120 秒）。Chrome 直接打开内联 PDF 阅读器时可能不产生下载事件，不要循环等待下载事件，保留在 HTML 页面执行即可。

   ```bash
   python3 scripts/save_opencli_pdf.py paper "$PDF_URL" ./paper.pdf
   ```

   若下载按钮跳转到另一域名（脚本提示 `WRONG_ORIGIN`），应按页面实际下载入口导航后再确认同源上下文，或在当前浏览器下载后从 Chrome 下载目录取回文件。

5. **常见错误分流**：
   - `HTTP 404`：回到当前页面重新提取真实 PDF 链接后重试一次，不要猜测多个 URL。
   - `HTTP 403` / `NOT_PDF`（无 PDF 文件头）：多半命中了登录页、验证码或无订阅拦截页；检查图书馆会话与该刊订阅权限，不要反复刷新。
   - 限流、账号冻结或访问受限提示：立即暂停该平台下载。
   - **批量熔断**：先验证第一篇；同一机构或出版商通道连续两篇因同一原因失败即暂停该通道，继续处理其余可用通道。

6. 检查脚本输出的 `has_eof` 与 `warning` 字段，并打开保存的文件核对题名、DOI 与正文完整性（短文可能只有一两页，不能单凭页数判错；部分出版商在未订阅时会返回仅含封面或摘要的 PDF）。确认无误后按第 3 步 `unbind` 或 `close` 释放会话。
