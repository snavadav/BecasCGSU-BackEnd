# Guía de despliegue — Portal de Becas CGSU

Servidor Linux (Ubuntu Server 22.04/24.04 LTS), 4 GB RAM, 50 GB de disco.
Arquitectura: **Nginx** (HTTPS, frontend estático y proxy) → **uvicorn/FastAPI** en
`127.0.0.1:8000` → **Supabase** (nube). Solo los puertos 22, 80 y 443 están abiertos.

Sustituye `__DOMINIO__` por el dominio que asigne la universidad.

## 1. Paquetes del sistema

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install nginx git python3 python3-venv python3-pip ufw unattended-upgrades
python3 --version   # debe ser 3.11 o superior
```

Node.js 22 LTS y pnpm (solo para compilar el frontend):

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt -y install nodejs
sudo corepack enable && corepack prepare pnpm@11 --activate
```

> Si Ubuntu 22.04 trae Python 3.10, instala 3.11+ (`sudo apt install python3.11 python3.11-venv`)
> y usa `python3.11` en el paso 3.

## 2. Firewall y usuario de servicio

```bash
sudo ufw default deny incoming
sudo ufw allow 22/tcp      # mejor: sudo ufw allow from <red-universidad> to any port 22
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo dpkg-reconfigure -plow unattended-upgrades   # parches de seguridad automáticos

sudo useradd --system --create-home --home-dir /opt/becascgsu --shell /usr/sbin/nologin becas
```

El servidor necesita **salida HTTPS** a `*.supabase.co` (base de datos), `github.com`,
`pypi.org` y `registry.npmjs.org`.

## 3. Backend

```bash
sudo -u becas git clone https://github.com/snavadav/BecasCGSU-BackEnd.git /opt/becascgsu/backend
cd /opt/becascgsu/backend/FastApi
sudo -u becas python3 -m venv .venv
sudo -u becas .venv/bin/pip install -r requirements.txt
```

Variables de entorno (fuera del repositorio, solo legibles por root y el servicio):

```bash
sudo mkdir -p /etc/becascgsu
sudo cp /opt/becascgsu/backend/FastApi/.env.example /etc/becascgsu/backend.env
sudo nano /etc/becascgsu/backend.env
sudo chown root:becas /etc/becascgsu/backend.env
sudo chmod 640 /etc/becascgsu/backend.env
```

Valores de producción en `backend.env`:

```
SUPABASE_URL=...            # Supabase → Project Settings → API
SUPABASE_ANON_KEY=...
SUPABASE_SERVICE_KEY=...    # secreta: nunca en el frontend ni en git
CORS_ORIGINS=https://__DOMINIO__
ENABLE_DOCS=false
CLIENT_IP_HEADER=X-Real-IP
TRUSTED_PROXIES=127.0.0.1,::1
```

Servicio systemd:

```bash
sudo cp /opt/becascgsu/backend/deploy/systemd/becascgsu-api.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now becascgsu-api
sudo systemctl status becascgsu-api
curl -s http://127.0.0.1:8000/   # {"status":"online",...}
```

## 4. Frontend

```bash
sudo -u becas git clone https://github.com/snavadav/BecasCGSU-FrontEnd.git /opt/becascgsu/frontend
cd /opt/becascgsu/frontend
sudo -u becas tee .env > /dev/null <<'EOF'
VITE_API_URL=/api
VITE_EMAILJS_PUBLIC_KEY=...
VITE_EMAILJS_SERVICE_ID=...
VITE_EMAILJS_TEMPLATE_CONTACT=...
VITE_EMAILJS_TEMPLATE_APP=...
VITE_ENV=production
EOF
sudo -u becas pnpm install --frozen-lockfile
sudo -u becas pnpm build
sudo mkdir -p /var/www/becascgsu
sudo rsync -a --delete dist/ /var/www/becascgsu/
```

`VITE_API_URL=/api` hace que el frontend y la API compartan dominio (sin CORS cruzado).

## 5. Nginx y HTTPS

```bash
sudo cp /opt/becascgsu/backend/deploy/nginx/security-headers.conf /etc/nginx/snippets/becascgsu-security-headers.conf
sudo cp /opt/becascgsu/backend/deploy/nginx/proxy.conf /etc/nginx/snippets/becascgsu-proxy.conf
sudo cp /opt/becascgsu/backend/deploy/nginx/becascgsu.conf /etc/nginx/sites-available/becascgsu.conf
sudo sed -i 's/__DOMINIO__/becas.ejemplo.udg.mx/g' /etc/nginx/sites-available/becascgsu.conf   # dominio real
sudo ln -s /etc/nginx/sites-available/becascgsu.conf /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
```

Certificado: coloca el de la universidad en `/etc/ssl/becascgsu/fullchain.pem` y
`privkey.pem` (`chmod 600` a la llave), **o** usa Let's Encrypt:

```bash
sudo apt -y install certbot python3-certbot-nginx
sudo certbot certonly --nginx -d __DOMINIO__
# y cambia las rutas ssl_certificate* a /etc/letsencrypt/live/__DOMINIO__/
```

```bash
sudo nginx -t && sudo systemctl reload nginx
```

## 6. Supabase

En el panel de Supabase → **Authentication → URL Configuration**, agrega
`https://__DOMINIO__` como Site URL / Redirect URL.

## 7. Verificación

```bash
curl -I https://__DOMINIO__/                 # 200 y cabeceras de seguridad
curl -s https://__DOMINIO__/api/             # {"status":"online",...}
curl -s -o /dev/null -w "%{http_code}\n" https://__DOMINIO__/api/docs   # 404 (docs apagadas)
curl -s -o /dev/null -w "%{http_code}\n" https://__DOMINIO__/.env       # 403/404
```

Abre el sitio, inicia sesión con una cuenta de administrador y revisa la consola del
navegador: no deben aparecer errores de Content-Security-Policy.

## 8. Actualizar a una nueva versión

```bash
cd /opt/becascgsu/backend && sudo -u becas git pull
sudo -u becas FastApi/.venv/bin/pip install -r FastApi/requirements.txt
sudo systemctl restart becascgsu-api

cd /opt/becascgsu/frontend && sudo -u becas git pull
sudo -u becas pnpm install --frozen-lockfile && sudo -u becas pnpm build
sudo rsync -a --delete dist/ /var/www/becascgsu/
```

## 9. Operación

- Logs de la API: `journalctl -u becascgsu-api -f`
- Logs de Nginx: `/var/log/nginx/access.log` y `error.log`
- La base de datos vive en Supabase: los respaldos se configuran allá
  (Database → Backups). En el servidor no hay datos que respaldar salvo
  `/etc/becascgsu/backend.env` y el certificado.
