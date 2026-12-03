# 部署到服务器：一步步教程

这份教程把 Banira 部署到一台 Linux 服务器上，按顺序做完就能让老师和学生通过 HTTPS 访问。命令以 **Ubuntu 24.04 / Debian 12** 为例，其他发行版换成对应的包管理器即可。原理和参数说明见 [docs/deployment.md](../docs/deployment.md)。

本目录里的文件可以直接复制使用：

| 文件 | 放到哪里 | 作用 |
|---|---|---|
| [banira.env.example](banira.env.example) | `/etc/banira/banira.env` | 主站配置 |
| [resource.env.example](resource.env.example) | `/etc/banira/resource.env` | 资源站配置 |
| [banira.service](banira.service) | `/etc/systemd/system/` | 主站服务 |
| [banira-resource.service](banira-resource.service) | `/etc/systemd/system/` | 资源站服务 |
| [banira-backup.service](banira-backup.service)、[banira-backup.timer](banira-backup.timer) | `/etc/systemd/system/` | 每日自动备份 |
| [Caddyfile](Caddyfile) | `/etc/caddy/Caddyfile` | HTTPS 反向代理 |

## 0. 准备

- 一台 Linux 服务器：2 核 CPU、2 GB 内存、20 GB 磁盘足够一个年级使用。
- **两个主机名**，都解析到这台服务器的 IP：
  - 主站，例如 `banira.example.edu.cn`：老师和学生登录、答题的地方。
  - 资源站，例如 `banira-res.example.net`：运行老师上传的 HTML 互动作业。它必须和主站不是同一个主机名，最好是另一个域名，这样作业里的脚本碰不到主站的登录状态。
- 服务器的 80 和 443 端口对外开放，Caddy 用它们自动申请 HTTPS 证书。只在校园网内使用时，见第 7 步末尾的说明。

下文中把 `banira.example.edu.cn` 和 `banira-res.example.net` 换成你自己的域名。

## 1. 安装系统软件

```sh
sudo apt update
sudo apt install -y git curl ca-certificates debian-keyring debian-archive-keyring apt-transport-https

# Node.js 22（只用来构建前端，构建完可以不再需要）
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs

# uv（管理 Python 和后端依赖）
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin sh

# Caddy（HTTPS 反向代理，自动申请证书）
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install -y caddy
```

检查版本：`node -v` 应为 v22.13 或更高，`uv --version` 有输出即可。

## 2. 建账号和目录

主站和资源站用两个不同的系统账号运行：资源站账号只能读公开的作业文件，读不到数据库和密钥。

```sh
sudo useradd --system --home /var/lib/banira --shell /usr/sbin/nologin banira
sudo useradd --system --no-create-home --shell /usr/sbin/nologin banira-res
sudo usermod -aG banira banira-res          # 让资源站能读公开作业

sudo install -d -o banira -g banira -m 750 /var/lib/banira
sudo install -d -o banira -g banira -m 700 /var/lib/banira/private   # 数据库只有主站能进
sudo install -d -o banira -g banira -m 700 /var/backups/banira
sudo install -d -o root -g root -m 755 /etc/banira
```

## 3. 下载代码并构建

```sh
sudo git clone https://github.com/wd-fz/Banira.git /opt/banira
sudo chown -R banira:banira /opt/banira
cd /opt/banira

sudo -u banira npm --prefix frontend ci
sudo -u banira npm --prefix frontend run build
sudo -u banira npm --prefix sdk ci
sudo -u banira npm --prefix sdk run build
sudo -u banira env UV_PYTHON_INSTALL_DIR=/opt/banira/.python uv sync --project backend --locked --python 3.12
```

最后一条会在 `/opt/banira/backend/.venv` 里装好后端和 Python 3.12，服务直接用这里的程序运行。

## 4. 写配置

生成两个随机密钥（运行两次，各用一个）：

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

```sh
sudo cp /opt/banira/deploy/banira.env.example /etc/banira/banira.env
sudo cp /opt/banira/deploy/resource.env.example /etc/banira/resource.env
sudo nano /etc/banira/banira.env       # 填 SECRET_KEY、RESOURCE_KEY 和两个域名
sudo nano /etc/banira/resource.env     # 填同一个 RESOURCE_KEY 和同样的两个域名

sudo chown banira:banira /etc/banira/banira.env && sudo chmod 600 /etc/banira/banira.env
sudo chown root:banira-res /etc/banira/resource.env && sudo chmod 640 /etc/banira/resource.env
```

注意：

- 两个文件里的 `BANIRA_RESOURCE_KEY` 必须相同；`BANIRA_SECRET_KEY` 只写在主站文件里。
- 两个 Origin 都以 `https://` 开头，结尾不带 `/`。
- 密钥一旦使用就不要再改：改了 `SECRET_KEY` 所有人需要重新登录。

## 5. 初始化数据库、判分沙箱和第一位老师

下面定义一个小命令，以 `banira` 身份、带上主站配置运行维护脚本：

```sh
banira-manage() {
  sudo -u banira sh -c 'set -a; . /etc/banira/banira.env; set +a; cd /opt/banira && umask 027 && backend/.venv/bin/python scripts/manage.py "$@"' _ "$@"
}

banira-manage db upgrade                  # 建表（以后升级也用它）
banira-manage python install              # 下载编程题判分用的 Python 沙箱（约 26 MB，自动校验）
banira-manage teacher create teacher      # 创建老师账号，按提示输入姓名和临时密码
```

服务器不能访问 GitHub 时，在能联网的电脑上下载
`https://github.com/vmware-labs/webassembly-language-runtimes/releases/download/python%2F3.12.0%2B20231211-040d5a6/python-3.12.0.wasm`，
上传到 `/opt/banira/runtime/python-3.12.0.wasm`（属主 `banira`），再运行一次 `banira-manage python install` 校验。不装沙箱也能用，只是编程题交卷后要老师手动给分。

## 6. 启动服务

```sh
sudo cp /opt/banira/deploy/banira.service /opt/banira/deploy/banira-resource.service \
        /opt/banira/deploy/banira-backup.service /opt/banira/deploy/banira-backup.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now banira banira-resource banira-backup.timer
systemctl status banira banira-resource --no-pager
```

两个服务都显示 `active (running)` 即可。它们只监听本机的 5000 和 5001 端口，外面通过 Caddy 访问。

## 7. 配置 HTTPS

```sh
sudo cp /opt/banira/deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile            # 把两个示例域名换成你的
sudo install -d -o caddy -g caddy /var/log/caddy
sudo systemctl reload caddy
```

几十秒后证书就签好了。打开 `https://你的主站域名`，用第 5 步创建的老师账号登录。第一次登录会要求修改密码。

**只在校园网内使用**（外网访问不到，Caddy 申请不到公网证书）：在 Caddyfile 每个站点块里加一行 `tls internal`，Caddy 会用自建 CA 签发证书。然后把 `/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt` 安装到学校电脑的受信任根证书里；或者用学校已有的证书，写成 `tls /path/cert.pem /path/key.pem`。

## 8. 检查是否正常

```sh
curl -sI https://banira.example.edu.cn | head -1                    # HTTP/2 200
curl -s https://banira.example.edu.cn/api/v1/auth/me                # {"viewer":null}
curl -sI https://banira-res.example.net/sdk/banira.js | head -1     # HTTP/2 200
banira-manage check-data                                            # 数据完整性检查
```

然后在网页里走一遍：老师建班级、建学生、导入 `examples/native-hwf.json`、发布；用学生账号答题、运行编程题、交卷。

## 日常维护

**升级到新版本**

```sh
cd /opt/banira
banira-manage backup /var/backups/banira/before-upgrade.zip
sudo -u banira git pull
sudo -u banira npm --prefix frontend ci && sudo -u banira npm --prefix frontend run build
sudo -u banira npm --prefix sdk ci && sudo -u banira npm --prefix sdk run build
sudo -u banira env UV_PYTHON_INSTALL_DIR=/opt/banira/.python uv sync --project backend --locked --python 3.12
banira-manage db upgrade
sudo systemctl restart banira banira-resource
```

**备份**：`banira-backup.timer` 每天 02:30 把数据库和附件打包到 `/var/backups/banira/`，保留 30 天。请再把这个目录定期复制到另一台机器或学校的存储上。手动备份：`banira-manage backup /var/backups/banira/手动.zip`。

**恢复**：

```sh
sudo systemctl stop banira banira-resource
banira-manage restore /var/backups/banira/banira-20261203-0230.zip
sudo systemctl start banira banira-resource
banira-manage check-data
```

**账号**：

```sh
banira-manage teacher create 用户名        # 再加一位老师
banira-manage reset-password 用户名        # 忘记密码时重设临时密码
banira-manage teacher deactivate 用户名    # 停用离职老师
banira-manage prune-audit                  # 清理过期日志和会话
```

## 常见问题

| 现象 | 原因和处理 |
|---|---|
| `systemctl status banira` 显示 `Set BANIRA_SECRET_KEY ...` | 配置文件里没填密钥，或密钥短于 32 个字符。 |
| `Production origins require HTTPS` | 两个 Origin 必须是 `https://`。 |
| `... require different hostnames` | 主站和资源站用了同一个主机名，换一个。 |
| 打开网页显示 `Banira frontend has not been built.` | 第 3 步的前端构建没做或失败，重新运行 `npm --prefix frontend run build`。 |
| 登录后马上掉线、提示来源不正确 | Caddyfile 的域名和配置文件里的 Origin 不一致，或 `BANIRA_PROXY_HOPS` 不是 `1`。 |
| HTML 互动作业打不开 | 检查资源站域名的解析和证书；两个配置文件中的 `BANIRA_RESOURCE_KEY` 是否相同；`journalctl -u banira-resource`。 |
| 编程题一直“待批改” | 沙箱没装：运行 `banira-manage python install`。 |
| 提示“作业服务繁忙” | 同时交卷的人很多时偶尔出现，稍后重试即可；频繁出现说明磁盘太慢，换 SSD。 |

查看日志：`journalctl -u banira -f`、`journalctl -u banira-resource -f`、`/var/log/caddy/banira.log`。
