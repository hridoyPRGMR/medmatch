# Host the demo on Azure for Students

Use mock data only. Without the optional password, anyone with the link can see
saved invoices.

## 1. Create the server (Azure portal)

**Virtual machines → Create**:

| Setting | Value |
| --- | --- |
| Image | Ubuntu Server 24.04 LTS, x64 |
| Size | `Standard_B2ats_v2` (or `Standard_B1s`), listed as free services eligible |
| Authentication | SSH public key |
| Inbound ports | SSH (22), HTTP (80), HTTPS (443) |
| OS disk | 64 GB Premium SSD (P6) |

If the size or region is refused, pick another region: student subscriptions are
restricted in some.

After it is created, open the VM's public IP and set a **DNS name label**, for
example `medmatch-demo`. Your address is then
`medmatch-demo.<region>.cloudapp.azure.com`.

## 2. Prepare the server

```bash
ssh <user>@<address>
# 4 GB swap: the VM has only 1 GB of memory and the build needs more.
sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && exit
```

## 3. Get the code and add secrets

Push the project to GitHub first, then on the server:

```bash
git clone <your-repo-url> medmatch && cd medmatch
cp medmatch-api/.env.example medmatch-api/.env
nano medmatch-api/.env      # set GEMINI_API_KEY
printf 'DOMAIN=%s\nPOSTGRES_PASSWORD=%s\n' \
  medmatch-demo.<region>.cloudapp.azure.com "$(openssl rand -hex 24)" > .env
```

## 4. Start

Build one image at a time to stay within memory. The first build is slow.

```bash
docker compose -f compose.prod.yaml build api
docker compose -f compose.prod.yaml build frontend
docker compose -f compose.prod.yaml up -d
```

Open `https://<your address>`.

## Request limit

Defaults: 20 per visitor per hour, 100 per day for everyone. To change them, add
`RATE_LIMIT_PER_HOUR` or `RATE_LIMIT_PER_DAY` to `.env` and run `up -d` again.
Counts reset when the API restarts. Also set a quota or budget on the Gemini key.

## Deploy from GitHub (manual button)

Do the steps above once first. The workflow expects the clone in `~/medmatch`.

**1. Make a key used only for deployment** (PowerShell on your PC):

```powershell
$server = "azureuser@<address>"
ssh-keygen -t ed25519 -N "" -C github-deploy -f "$HOME\.ssh\medmatch_deploy"
Get-Content "$HOME\.ssh\medmatch_deploy.pub" |
  ssh -i "<your .pem key>" $server "cat >> ~/.ssh/authorized_keys"
```

**2. Add one repository secret** in GitHub: Settings → Secrets and variables →
Actions → New repository secret. Name it `SSH_KEY` and paste the result of:

```powershell
Get-Content "$HOME\.ssh\medmatch_deploy" -Raw | Set-Clipboard
```

The server's address, username and public host key are in
`.github/workflows/deploy.yml`; change them there if the VM is recreated.

**3. Deploy:** commit and push, then GitHub → **Actions** → **Deploy** →
**Run workflow** on `main`. It tests, builds the images, and deploys. If tests
or the build fail, the server is not touched.

To revoke GitHub's access, delete the `github-deploy` line from
`~/.ssh/authorized_keys` on the server.

To go back to an earlier version, set `TAG=` in the server's `.env` to that
commit's full SHA. The image is pulled again only while you are logged in to
ghcr.io, or if the packages are public. Database changes are not undone.

## Logs and cost

```bash
docker compose -f compose.prod.yaml logs -f api worker
```

Check **Cost Management** in the portal after a few days. Anything outside the
free allowance, possibly the public IP, is taken from the $100 credit.
