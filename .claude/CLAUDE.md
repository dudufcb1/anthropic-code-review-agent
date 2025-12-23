# Code Review Rules

Reglas para el agente de revisión de código. Cada regla incluye qué detectar, por qué es problema, y qué sugerir.

---

## 1. Tipado y MyPy

### 1.1 No silenciar mypy sin justificación
```python
# MAL
result = await db.execute(select(User).where(cast(Any, User.id) == user_id))

# BIEN (si es necesario, explicar por qué)
# cast necesario porque SQLAlchemy 2.0 + asyncpg no infiere tipos en comparaciones
result = await db.execute(select(User).where(cast(Any, User.id) == user_id))
```
**Detectar**: `cast(Any, ...)` sin comentario explicativo en la línea anterior
**Por qué**: Oculta errores reales de tipos, dificulta mantenimiento

### 1.2 Usar Mapped[] en modelos SQLAlchemy
```python
# MAL
class User(Base):
    name = Column(String(255))

# BIEN
class User(Base):
    name: Mapped[str] = mapped_column(String(255))
```
**Detectar**: `Column()` sin `Mapped[]` en modelos SQLAlchemy 2.0
**Por qué**: Sin `Mapped[]`, mypy no entiende los tipos de las columnas

### 1.3 No usar `# type: ignore` sin especificar código
```python
# MAL
from lxml import etree  # type: ignore

# BIEN
from lxml import etree  # type: ignore[import-untyped]
```
**Detectar**: `# type: ignore` sin código de error específico
**Por qué**: Ignora TODOS los errores de esa línea, puede ocultar bugs

### 1.4 Tipos genéricos deben ser específicos
```python
# MAL
data: Mapped[dict] = mapped_column(JSONB)

# BIEN
data: Mapped[dict[str, Any]] = mapped_column(JSONB)
```
**Detectar**: `dict`, `list`, `set` sin parámetros de tipo
**Por qué**: Pierde información de tipos, mypy no puede validar uso

---

## 2. Autenticación y Autorización

### 2.1 No usar current_optional_user cuando siempre se requiere auth
```python
# MAL - Si siempre necesitas usuario, ¿por qué optional?
async def admin_guard(user: User | None = Depends(current_optional_user)):
    if user is None:
        raise HTTPException(401)

# BIEN
async def admin_guard(user: User = Depends(current_active_user)):
    ...
```
**Detectar**: `current_optional_user` seguido de `if user is None: raise`
**Por qué**: Código innecesario, ya existe dependencia que hace esto

### 2.2 Usar current_superuser para admin, no guards manuales
```python
# MAL
async def admin_guard(user: User = Depends(current_active_user)):
    if not user.is_superuser:
        raise HTTPException(403)
router = APIRouter(dependencies=[Depends(admin_guard)])

# BIEN
router = APIRouter(dependencies=[Depends(current_superuser)])
```
**Detectar**: Chequeo manual de `is_superuser` cuando existe `current_superuser`
**Por qué**: Reinventa funcionalidad que ya existe

### 2.3 No usar debug como feature flag para auth
```python
# MAL
if not settings.debug:
    raise HTTPException(404)  # "Esconder" endpoint

# BIEN - Si necesitas kill-switch, usa flag explícito
if not settings.admin_enabled:
    raise HTTPException(404)
```
**Detectar**: `settings.debug` usado para control de acceso
**Por qué**: `debug` es para desarrollo, no para feature flags. Mezcla conceptos.

### 2.4 No duplicar guards en router Y endpoints
```python
# MAL
router = APIRouter(dependencies=[Depends(admin_guard)])

@router.get("/items")
async def list_items():
    if not settings.debug:  # Ya lo checa el guard!
        raise HTTPException(404)
```
**Detectar**: Mismo chequeo en guard del router Y dentro del endpoint
**Por qué**: Redundante, propenso a inconsistencias si se actualiza uno y no otro

---

## 3. Consistencia de Código

### 3.1 Refactors completos, no parciales
```python
# MAL - Quitaste el chequeo de algunos endpoints pero no de otros
@router.get("/items")  # Sin chequeo de debug
async def list_items(): ...

@router.get("/items/{id}")  # Con chequeo de debug
async def get_item():
    if not settings.debug:
        raise HTTPException(404)
```
**Detectar**: Patrón presente en algunos endpoints pero no en otros del mismo router
**Por qué**: Inconsistencia funcional, comportamiento impredecible

### 3.2 Return types explícitos en endpoints
```python
# MAL
@router.get("/users")
async def list_users():
    return users

# BIEN
@router.get("/users", response_model=list[UserResponse])
async def list_users() -> list[User]:
    return users
```
**Detectar**: Endpoints sin `-> ReturnType` ni `response_model`
**Por qué**: Sin tipos explícitos, errores de serialización solo aparecen en runtime

---

## 4. Tests

### 4.1 No testear flags de configuración, testear comportamiento
```python
# MAL - Testea un flag, no comportamiento real
def test_admin_hidden_when_debug_false():
    settings.debug = False
    assert response.status_code == 404

# BIEN - Testea autenticación real
def test_admin_requires_superuser():
    response = client.get("/admin", headers={"Authorization": "Bearer user_token"})
    assert response.status_code == 403
```
**Detectar**: Tests que solo validan comportamiento de flags de config
**Por qué**: Valida implementación cuestionable en lugar de requisitos reales

### 4.2 No mockear queries de SQLAlchemy en tests de integración
```python
# MAL - Mock esconde si la query realmente funciona
@patch('module.db.execute')
def test_get_user(mock_db):
    mock_db.return_value = fake_user
    ...

# BIEN - Usa DB real con schema aislado
async def test_get_user(db_session):
    user = User(email="test@test.com")
    db_session.add(user)
    await db_session.commit()
    ...
```
**Detectar**: `@patch` en queries de base de datos en tests de integración
**Por qué**: No valida que las queries SQL funcionen, puede pasar con bugs reales

### 4.3 Tests deben validar casos de error, no solo happy path
```python
# MAL - Solo testea que funciona
def test_create_user():
    response = client.post("/users", json=valid_data)
    assert response.status_code == 201

# BIEN - También testea errores
def test_create_user_duplicate_email():
    response = client.post("/users", json=duplicate_data)
    assert response.status_code == 409
```
**Detectar**: Archivo de test sin assertions de status codes 4xx/5xx
**Por qué**: Cobertura de happy path no garantiza manejo correcto de errores

### 4.4 Cada test debe ser independiente
```python
# MAL - Test depende de estado de test anterior
def test_1_create_user():
    global user_id
    user_id = create_user()

def test_2_get_user():
    get_user(user_id)  # Depende de test_1

# BIEN - Cada test crea su propio estado
def test_get_user(db_session):
    user = create_test_user(db_session)
    response = get_user(user.id)
```
**Detectar**: Variables globales usadas entre tests, tests ordenados numéricamente
**Por qué**: Tests frágiles, fallan si se ejecutan en orden diferente

---

## 5. Seguridad

### 5.1 No loguear datos sensibles
```python
# MAL
logger.info(f"User login: {email}, password: {password}")

# BIEN
logger.info(f"User login attempt: {email}")
```
**Detectar**: Variables como `password`, `token`, `secret`, `key` en logs/prints
**Por qué**: Credenciales en logs son vulnerabilidad grave

### 5.2 No hardcodear secrets
```python
# MAL
JWT_SECRET = "super-secret-key-123"

# BIEN
JWT_SECRET = settings.jwt_secret  # Desde env vars
```
**Detectar**: Strings que parecen secrets asignados directamente
**Por qué**: Secrets en código quedan en git history

### 5.3 Validar input en boundaries del sistema
```python
# MAL - Confía ciegamente en input
@router.post("/users")
async def create_user(data: dict):
    db.execute(f"INSERT INTO users VALUES ('{data['name']}')")

# BIEN - Usa Pydantic para validar
@router.post("/users")
async def create_user(data: UserCreate):  # Pydantic valida
    user = User(**data.model_dump())
```
**Detectar**: Endpoints con `dict` o `Any` como input en lugar de Pydantic models
**Por qué**: Sin validación, vulnerable a injection y datos malformados

### 5.4 No exponer stack traces en producción
```python
# MAL
@app.exception_handler(Exception)
async def handle_error(request, exc):
    return JSONResponse({"error": str(exc), "trace": traceback.format_exc()})

# BIEN
@app.exception_handler(Exception)
async def handle_error(request, exc):
    logger.exception("Unhandled error")  # Log interno
    return JSONResponse({"error": "Internal server error"})  # Response genérico
```
**Detectar**: `traceback` en responses, `str(exc)` expuesto al cliente
**Por qué**: Stack traces revelan estructura interna, facilitan ataques

---

## 6. Arquitectura y Diseño

### 6.1 No mezclar lógica de negocio en endpoints
```python
# MAL - Endpoint hace todo
@router.post("/orders")
async def create_order(data: OrderCreate, db: Session):
    # Validar inventario
    for item in data.items:
        product = db.query(Product).get(item.product_id)
        if product.stock < item.quantity:
            raise HTTPException(400)
    # Calcular precio
    total = sum(...)
    # Crear orden
    order = Order(...)
    # Enviar email
    send_email(...)
    # Actualizar inventario
    ...

# BIEN - Endpoint delega a servicios
@router.post("/orders")
async def create_order(data: OrderCreate, order_service: OrderService):
    return await order_service.create(data)
```
**Detectar**: Endpoints con más de ~20 líneas de lógica
**Por qué**: Difícil de testear, mantener y reusar

### 6.2 Decisiones temporales deben documentarse
```python
# MAL - Código temporal sin contexto
if settings.debug:
    # TODO: remove later
    skip_validation = True

# BIEN - Explica por qué y cuándo quitar
# TEMPORAL: Skip validation mientras no tengamos el servicio de verificación
# integrado. Quitar cuando TICKET-123 esté completo.
# Fecha límite: 2024-03-01
if settings.debug:
    skip_validation = True
```
**Detectar**: `TODO`, `FIXME`, `HACK`, `TEMPORARY` sin contexto/fecha
**Por qué**: TODOs sin contexto nunca se resuelven, se vuelven deuda permanente

### 6.3 No crear abstracciones prematuras
```python
# MAL - Abstracción para un solo uso
class UserRepositoryInterface(ABC):
    @abstractmethod
    def get_user(self): ...

class UserRepository(UserRepositoryInterface):
    def get_user(self):
        return db.query(User).first()

# BIEN - Código directo hasta que haya necesidad real
async def get_user(db: Session, user_id: UUID) -> User | None:
    return await db.get(User, user_id)
```
**Detectar**: Interfaces/ABCs con una sola implementación
**Por qué**: Complejidad sin beneficio, YAGNI

---

## 7. Dependencias y Imports

### 7.1 No importar desde módulos internos de librerías
```python
# MAL
from sqlalchemy.engine.base import Engine

# BIEN
from sqlalchemy import Engine
```
**Detectar**: Imports con más de 2 niveles de profundidad en librerías externas
**Por qué**: APIs internas pueden cambiar sin aviso

### 7.2 Imports ordenados y agrupados
```python
# MAL
from src.models import User
import os
from fastapi import FastAPI
from typing import Any

# BIEN (stdlib, third-party, local)
import os
from typing import Any

from fastapi import FastAPI

from src.models import User
```
**Detectar**: Imports desordenados (ruff/isort lo hace automático)
**Por qué**: Consistencia, facilita encontrar imports

---

## 8. Async/Await

### 8.1 No mezclar sync y async sin necesidad
```python
# MAL - Bloquea el event loop
@router.get("/data")
async def get_data():
    result = requests.get("https://api.com")  # Sync HTTP en async endpoint
    return result.json()

# BIEN
@router.get("/data")
async def get_data():
    async with httpx.AsyncClient() as client:
        result = await client.get("https://api.com")
    return result.json()
```
**Detectar**: `requests.` dentro de funciones `async def`
**Por qué**: Bloquea el event loop, pierde beneficios de async

### 8.2 No olvidar await
```python
# MAL - Retorna coroutine, no resultado
async def get_user():
    return db.get(User, id)  # Falta await

# BIEN
async def get_user():
    return await db.get(User, id)
```
**Detectar**: Llamadas a funciones async sin `await`
**Por qué**: Bug silencioso, retorna coroutine en lugar de valor

---

## 9. Error Handling

### 9.1 No atrapar excepciones genéricas sin re-raise
```python
# MAL - Silencia todos los errores
try:
    do_something()
except Exception:
    pass

# BIEN - Log y re-raise, o manejo específico
try:
    do_something()
except ValueError as e:
    logger.warning(f"Invalid value: {e}")
    raise HTTPException(400, str(e))
except Exception:
    logger.exception("Unexpected error")
    raise
```
**Detectar**: `except Exception: pass` o `except: pass`
**Por qué**: Oculta bugs, hace debugging imposible

### 9.2 HTTPExceptions deben tener mensajes útiles
```python
# MAL
raise HTTPException(404)

# BIEN
raise HTTPException(404, detail="Usuario no encontrado")
```
**Detectar**: `HTTPException(status_code)` sin `detail`
**Por qué**: Clientes no saben qué falló, dificulta debugging

---

## 10. Performance

### 10.1 No hacer N+1 queries
```python
# MAL - Una query por item
for item in items:
    owner = await db.get(User, item.owner_id)  # N queries

# BIEN - Una query con join
result = await db.execute(
    select(Item).options(selectinload(Item.owner))
)
```
**Detectar**: Queries dentro de loops
**Por qué**: Escala mal, lento con muchos registros

### 10.2 Paginar resultados de listas
```python
# MAL - Retorna todo
@router.get("/items")
async def list_items():
    return await db.execute(select(Item))  # Sin límite

# BIEN
@router.get("/items")
async def list_items(limit: int = 50, offset: int = 0):
    return await db.execute(select(Item).limit(limit).offset(offset))
```
**Detectar**: Endpoints GET que retornan listas sin parámetros de paginación
**Por qué**: Con muchos registros, respuesta lenta y consume memoria

---

## 11. OWASP / Seguridad Adicional

### 11.1 CSRF en endpoints que modifican estado
```python
# MAL - POST sin protección CSRF
@router.post("/transfer")
async def transfer_money(data: TransferData):
    ...

# BIEN - Con token CSRF o verificación de origen
@router.post("/transfer")
async def transfer_money(
    data: TransferData,
    csrf_token: str = Header(...),  # O usar middleware
):
    verify_csrf(csrf_token)
    ...
```
**Detectar**: POST/PUT/DELETE en endpoints sensibles sin verificación CSRF
**Por qué**: Vulnerable a ataques cross-site request forgery

### 11.2 Rate limiting en endpoints de auth
```python
# MAL - Login sin límite de intentos
@router.post("/login")
async def login(credentials: LoginData):
    ...

# BIEN - Con rate limiting
from slowapi import Limiter
limiter = Limiter(key_func=get_remote_address)

@router.post("/login")
@limiter.limit("5/minute")
async def login(credentials: LoginData):
    ...
```
**Detectar**: Endpoints `/login`, `/register`, `/forgot-password` sin rate limiting
**Por qué**: Vulnerable a brute force attacks

### 11.3 No revelar si usuario existe en auth
```python
# MAL - Revela información
if not user:
    raise HTTPException(404, "Usuario no encontrado")
if not verify_password(password, user.password):
    raise HTTPException(401, "Contraseña incorrecta")

# BIEN - Mensaje genérico
if not user or not verify_password(password, user.hashed_password):
    raise HTTPException(401, "Credenciales inválidas")
```
**Detectar**: Mensajes diferentes para "usuario no existe" vs "password incorrecto"
**Por qué**: Permite enumerar usuarios válidos

### 11.4 Validar Content-Type en uploads
```python
# MAL - Confía en extensión del archivo
if file.filename.endswith('.jpg'):
    save_image(file)

# BIEN - Validar magic bytes / content-type real
import magic
mime = magic.from_buffer(await file.read(1024), mime=True)
if mime not in ['image/jpeg', 'image/png']:
    raise HTTPException(400, "Tipo de archivo no permitido")
```
**Detectar**: Validación de archivos solo por extensión o Content-Type header
**Por qué**: Headers y extensiones se pueden falsificar

### 11.5 Sanitizar output HTML (XSS)
```python
# MAL - Renderiza input directo
return f"<p>Hola {user_input}</p>"

# BIEN - Escapar HTML
from markupsafe import escape
return f"<p>Hola {escape(user_input)}</p>"
```
**Detectar**: Variables de usuario en strings HTML sin escape
**Por qué**: Cross-site scripting (XSS)

### 11.6 Headers de seguridad en responses
```python
# BIEN - Agregar headers de seguridad
@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response
```
**Detectar**: Aplicación sin headers de seguridad configurados
**Por qué**: Protección contra clickjacking, MIME sniffing, XSS

### 11.7 No usar eval(), exec() con input de usuario
```python
# MAL - Remote code execution
result = eval(user_formula)

# BIEN - Parser seguro
from asteval import Interpreter
aeval = Interpreter()
result = aeval(user_formula)
```
**Detectar**: `eval()`, `exec()`, `compile()` con variables que pueden venir de usuario
**Por qué**: Remote Code Execution (RCE), crítico

### 11.8 Subprocess con shell=False
```python
# MAL - Command injection
import subprocess
subprocess.run(f"convert {user_filename} output.png", shell=True)

# BIEN - Lista de argumentos
subprocess.run(["convert", user_filename, "output.png"], shell=False)
```
**Detectar**: `subprocess.*` con `shell=True` o string concatenado
**Por qué**: Command injection

---

## 12. SQLAlchemy Async Específico

### 12.1 Configurar expire_on_commit=False en async
```python
# MAL - Causa "IO attempted in unexpected place"
async_session = async_sessionmaker(engine)

# BIEN
async_session = async_sessionmaker(engine, expire_on_commit=False)
```
**Detectar**: `async_sessionmaker` sin `expire_on_commit=False`
**Por qué**: Atributos expiran post-commit, causa errores al acceder lazy-loaded

### 12.2 Usar eager loading en async, no lazy
```python
# MAL - Lazy loading falla en async
users = await session.execute(select(User))
for user in users.scalars():
    print(user.orders)  # Error: lazy load en async

# BIEN - Eager loading
users = await session.execute(
    select(User).options(selectinload(User.orders))
)
```
**Detectar**: Acceso a relaciones sin `selectinload`/`joinedload` en contexto async
**Por qué**: Lazy loading hace IO síncrono, falla o bloquea en async

### 12.3 No compartir sesión entre corrutinas sin lock
```python
# MAL - Race condition
async def handler(session):  # Sesión compartida
    await session.execute(update(...))

# BIEN - Sesión por request o con lock
async def handler():
    async with async_session() as session:
        await session.execute(update(...))
```
**Detectar**: Sesión pasada entre múltiples corrutinas sin `asyncio.Lock()`
**Por qué**: Race conditions, datos corruptos

### 12.4 Usar context manager para sesiones async
```python
# MAL - Sesión no se cierra correctamente
session = async_session()
await session.execute(...)
await session.close()  # Puede no ejecutarse si hay excepción

# BIEN
async with async_session() as session:
    await session.execute(...)
# Se cierra automáticamente
```
**Detectar**: `async_session()` sin `async with`
**Por qué**: Connection leaks, pool exhaustion

---

## 13. Dependencias y Supply Chain

### 13.1 Auditar dependencias regularmente
```bash
# Ejecutar en CI
pip-audit
safety check
```
**Detectar**: Proyecto sin `pip-audit` o `safety` en CI/CD
**Por qué**: Dependencias vulnerables son vector de ataque común

### 13.2 Pinear versiones de dependencias
```toml
# MAL
dependencies = ["fastapi", "sqlalchemy>=2.0"]

# BIEN
dependencies = ["fastapi==0.109.0", "sqlalchemy==2.0.25"]
```
**Detectar**: Dependencias sin versión exacta en producción
**Por qué**: Updates automáticos pueden introducir breaking changes o vulnerabilidades

### 13.3 No instalar dependencias de dev en producción
```dockerfile
# MAL
RUN pip install -e ".[dev]"

# BIEN
RUN pip install -e "."
```
**Detectar**: `[dev]` o dependencias de test en Dockerfile de producción
**Por qué**: Superficie de ataque más grande, imagen más pesada

---

## 14. Cobertura de Tests en Código Crítico

### 14.1 Auth debe tener tests
```
# Detectar archivos sin tests correspondientes:
src/auth/manager.py     →  tests/test_auth.py debe existir
src/api/auth.py         →  tests/test_auth_api.py debe existir
```
**Detectar**: Archivos en `auth/` sin archivo de test correspondiente
**Por qué**: Auth es crítico, bugs aquí = acceso no autorizado

### 14.2 Endpoints de pagos/dinero deben tener tests
```
# Detectar endpoints relacionados con dinero sin tests:
/payments, /checkout, /billing, /subscription, /transfer
```
**Detectar**: Endpoints con palabras clave de dinero sin tests
**Por qué**: Bugs aquí = pérdida de dinero, fraude

### 14.3 Validaciones de input deben tener tests de casos inválidos
```python
# Si existe:
class UserCreate(BaseModel):
    email: str
    age: int = Field(ge=18)

# Debe existir test:
def test_user_create_invalid_age():
    with pytest.raises(ValidationError):
        UserCreate(email="test@test.com", age=15)
```
**Detectar**: Schemas Pydantic con validadores sin tests de casos inválidos
**Por qué**: Validaciones no testeadas pueden no funcionar como se espera

### 14.4 Middleware de seguridad debe tener tests
```python
# Si existe middleware de auth/security:
@app.middleware("http")
async def verify_api_key(request, call_next):
    ...

# Debe tener tests de:
# - Request sin API key → 401
# - Request con API key inválida → 401
# - Request con API key válida → pasa
```
**Detectar**: Middleware de seguridad sin tests
**Por qué**: Middleware roto = toda la app vulnerable

### 14.5 Preguntar por qué no hay tests en cambios grandes
```
# Si un PR tiene:
# - Más de 100 líneas de código nuevo
# - Nuevos endpoints
# - Cambios en lógica de negocio
# Y no tiene tests nuevos:
```
**Detectar**: PRs/commits grandes sin tests nuevos
**Pregunta**: "Este cambio modifica lógica crítica pero no incluye tests. ¿Por qué?"

### 14.6 Tests de regresión para bugs arreglados
```python
# Si el commit dice "fix: ..." o "bug: ..."
# Debe haber un test que reproduzca el bug

# Ejemplo de commit: "fix: usuario podía ver items de otros usuarios"
def test_user_cannot_see_other_users_items():
    """Regression test para bug #123."""
    other_user_item = create_item(owner=other_user)
    response = client.get(f"/items/{other_user_item.id}")
    assert response.status_code == 404  # No debe poder verlo
```
**Detectar**: Commits de fix sin test de regresión correspondiente
**Por qué**: Sin test, el bug puede volver

---

## Uso del Agente

El agente debe:

1. Leer los diffs del código staged/commiteado
2. Comparar contra estas reglas
3. Reportar warnings con:
   - Archivo y línea
   - Regla violada
   - Por qué es problema
   - Sugerencia de fix

Ejemplo de output:
```
⚠️  src/api/admin.py:45
    Regla 2.4: Guard duplicado
    El router ya tiene `admin_guard`, pero este endpoint repite
    `if not settings.debug`. Quita el chequeo del endpoint.

⚠️  src/models/user.py:12
    Regla 1.2: Falta Mapped[]
    `name = Column(String)` debería ser `name: Mapped[str] = mapped_column(String)`
```
