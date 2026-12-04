# Deployment on AWS

## What was deployed
| Item | Value |
|---|---|
| Region | ap-southeast-2 (Sydney) |
| Server | EC2 `t3.micro`: 2 vCPU, 1 GiB RAM |
| Operating system | Ubuntu Server 24.04 LTS |
| Disk | 16 GiB gp3 EBS (not encrypted in this demo) |
| Firewall (security group) | Inbound TCP 22 (SSH) and TCP 8000 (API), both from 0.0.0.0/0 for the demo |
| IAM role | `transfer-ec2-role` with the managed policy `CloudWatchLogsFullAccess` |
| Containers | `transfer-api` (FastAPI) and `transfer-db` (postgres:16), started by Docker Compose |
| Logs | CloudWatch log group `transfer-api` |

```
Client --HTTP:8000--> EC2 (Ubuntu) --> Docker: transfer-api --> Docker: transfer-db (volume pgdata)
                                          |
                                          +--> CloudWatch Logs (log group transfer-api)
```

## Steps
1. **Launch the server.** EC2, Launch instance: name `transfer-api-server`, Ubuntu Server 24.04 LTS, `t3.micro` (free-tier eligible), 16 GiB storage. Add two inbound rules: SSH (22) and Custom TCP 8000. (Screenshots 02 to 05.)
2. **Create the IAM role.** IAM, Roles, Create role: trusted entity AWS service, use case EC2, policy `CloudWatchLogsFullAccess`, name `transfer-ec2-role`. Attach it to the instance: Actions, Security, Modify IAM role.
3. **Connect.** EC2 Instance Connect from the browser.
4. **Install and download the code:**
   ```bash
   sudo apt-get update
   sudo apt-get install -y docker.io docker-compose-v2 git python3-httpx
   git clone https://github.com/razzaq-ml-ds/Reliable-Money-Transfer-Service.git
   cd Reliable-Money-Transfer-Service
   ```
5. **Start with CloudWatch logging:**
   ```bash
   sudo docker compose -f docker-compose.yml -f docker-compose.aws.yml up -d --build
   sudo docker compose ps
   curl localhost:8000/health
   ```
   The last command must print `{"status":"ok"}`.
6. **Open the API** at `http://<public-ip>:8000/docs`.
7. **Check logging.** `sudo docker inspect transfer-api --format '{{.HostConfig.LogConfig.Type}}'` must print `awslogs`. In the console: CloudWatch, Logs, Log management, `transfer-api`. (Screenshot 08.)

## Measurements on AWS
* Load test, from a laptop: `python scripts/load_test.py --url http://<public-ip>:8000 --users 20 --duration 30`
* Failure and recovery, on the server (inside the project folder):
  ```bash
  sudo python3 scripts/measure_ttr.py          # container killed, operator restarts it
  sudo python3 scripts/measure_ttr.py --auto   # app crashes, Docker restarts it
  ```
  (Screenshots 06 and 07.)

## Security notes for this demo
* HTTP only. The browser shows "Not secure". A real deployment would use a load balancer with an ACM certificate.
* SSH and port 8000 are open to all addresses. A real deployment would restrict SSH to a known IP.
* The IAM policy is wider than needed. A real deployment would allow writing only to the one log group.
* The database password is in `docker-compose.yml`. A real deployment would use AWS Secrets Manager.
* `ENABLE_CHAOS=true` exposes `/chaos/crash`. Remove it outside experiments.
* PostgreSQL port 5432 is not published to the internet.

## Cost (estimate if left running 24x7)
EC2 t3.micro about US$9.6, 16 GiB EBS about US$1.5, public IPv4 address about US$3.7, CloudWatch logs very small: roughly **US$15 (about ₹1,300) per month**.
Prices are approximate; check the AWS Pricing Calculator. The project used AWS Free plan credits.

## Clean up
After the evaluation, terminate the EC2 instance (EC2, Instances, Instance state, Terminate) and delete the CloudWatch log group so nothing keeps running.
The public IP changes if the instance is stopped and started.

## Demo script (about 5 minutes)
1. Show the architecture slide.
2. Open `http://<public-ip>:8000/docs`: create two wallets and make a transfer. Press Execute again with the same key and show `idempotent_replay: true` and the unchanged balance.
3. Show the CloudWatch log group.
4. On the server, run `sudo python3 scripts/measure_ttr.py --auto` and show the TTR.
5. Show the results slide and the GitHub repository.
