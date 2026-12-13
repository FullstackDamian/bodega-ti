"""Crea el primer usuario admin si la tabla usuario está vacía.

Uso (una sola vez):
  set BOOTSTRAP_ADMIN_EMAIL=admin@bodega.local
  set BOOTSTRAP_ADMIN_PASSWORD=TuClaveSegura123
  python scripts/bootstrap_admin.py
"""

import asyncio
import os
import sys

import asyncpg
from dotenv import load_dotenv

# Permite ejecutar desde la raíz del repo
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.security import hash_password

load_dotenv()


async def main() -> None:
    email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip()
    password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "").strip()
    if not email or not password:
        print(
            "Faltan BOOTSTRAP_ADMIN_EMAIL y/o BOOTSTRAP_ADMIN_PASSWORD en .env o en el entorno.",
            file=sys.stderr,
        )
        sys.exit(1)
    if len(password) < 8:
        print("BOOTSTRAP_ADMIN_PASSWORD debe tener al menos 8 caracteres.", file=sys.stderr)
        sys.exit(1)

    schema = os.getenv("DB_SCHEMA", "bodega_ti")
    conn = await asyncpg.connect(
        host=os.getenv("DB_HOST"),
        port=int(os.getenv("DB_PORT", 5432)),
        database=os.getenv("DB_NAME"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASSWORD"),
    )

    total = await conn.fetchval(f"SELECT COUNT(*) FROM {schema}.usuario")
    if total > 0:
        print(f"Ya existen {total} usuario(s). Bootstrap omitido.")
        await conn.close()
        return

    rol = await conn.fetchrow(
        f"SELECT uuid FROM {schema}.rol WHERE nombre = 'admin' LIMIT 1"
    )
    agencia = await conn.fetchrow(
        f"SELECT uuid FROM {schema}.agencia WHERE activa = true ORDER BY nombre LIMIT 1"
    )
    if rol is None or agencia is None:
        print("No hay rol admin o agencia activa en la BD.", file=sys.stderr)
        await conn.close()
        sys.exit(1)

    password_hash = await hash_password(password)
    await conn.execute(
        f"""
        INSERT INTO {schema}.usuario
            (nombre, correo, password_hash, rol_uuid, agencia_uuid, bodega_uuid, activo)
        VALUES ($1, $2, $3, $4, $5, NULL, true)
        """,
        "Administrador",
        email,
        password_hash,
        str(rol["uuid"]),
        str(agencia["uuid"]),
    )
    await conn.close()
    print(f"Usuario admin creado: {email}")


if __name__ == "__main__":
    asyncio.run(main())
