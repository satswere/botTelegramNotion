# Sistema de Logging Profesional

Configuración actual y guía para nuevos logs del proyecto Bot Telegram → Notion. Estas recomendaciones no implican que todos los módulos existentes las cumplan: quedan mensajes y trazas por revisar antes de compartir logs.

## 📋 Tabla de Contenidos

- [Filosofía](#filosofía)
- [Configuración](#configuración)
- [Niveles de Log](#niveles-de-log)
- [Formato Estándar](#formato-estándar)
- [Emojis y Convenciones](#emojis-y-convenciones)
- [Mejores Prácticas](#mejores-prácticas)
- [Ejemplos por Capa](#ejemplos-por-capa)
- [Troubleshooting](#troubleshooting)

## 🎯 Filosofía

### Principios

1. **Claridad**: Cada log debe ser auto-explicativo
2. **Contexto**: Incluir operación, tipo de error y métricas no sensibles
3. **Consistencia**: Formato uniforme en todo el proyecto
4. **Sensibilidad**: NO loguear credenciales, URLs con tokens, contenido de tickets ni datos personales
5. **Performance**: Evitar payloads y mensajes repetitivos; el FileHandler actual es síncrono

### Objetivos

- ✅ Facilitar debugging en desarrollo
- ✅ Monitorear salud del sistema en producción
- ✅ Auditar operaciones críticas
- ✅ Diagnosticar errores rápidamente

## ⚙️ Configuración

### Setup Básico

```python
import logging

logger = logging.getLogger(__name__)
```

### Configuración Global ([main.py](../main.py))

```python
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log', encoding='utf-8'),
        logging.StreamHandler()  # Console
    ]
)
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)
```

El archivo `bot.log` se escribe en el directorio de trabajo, no en `storage/logs`. La configuración actual no lee `LOG_LEVEL` ni `ENVIRONMENT`. No hay rotación automática configurada: limita el acceso, la retención y el tamaño mediante la operación del servicio.

### Diagnóstico Local Controlado

Usa datos sintéticos y activa DEBUG solo para el módulo investigado después de revisar sus mensajes. No actives DEBUG global ni logging HTTP detallado con credenciales reales; las URLs de Telegram pueden incluir el token.

```python
logging.getLogger('application.use_cases.process_bet_image').setLevel(logging.DEBUG)
```

## 📊 Niveles de Log

### DEBUG (🔍)

**Cuándo usar**: Información muy detallada para debugging

```python
logger.debug("🔍 Buscando apuesta")
logger.debug("🔍 Preparando consulta paginada")
logger.debug("🔍 Normalizando nombre de archivo")
```

**Características**:
- Flujo interno de funciones
- Etapas y métricas no sensibles
- Decisiones condicionales
- NO debe aparecer en producción

### INFO (✅ ℹ️ 📊)

**Cuándo usar**: Eventos normales importantes

```python
logger.info("✅ Apuesta guardada exitosamente")
logger.info("📸 Procesando imagen")
logger.info("🚀 Bot iniciado correctamente")
```

**Características**:
- Inicio/fin de operaciones importantes
- Hitos del flujo principal
- Confirmaciones de acciones
- Default en producción

### WARNING (⚠️)

**Cuándo usar**: Situación anormal pero manejable

```python
logger.warning(f"⚠️ No se encontró Monto_Apostado en analyzed_data")
logger.warning(f"⚠️ Reintentando operación ({attempt}/{max_attempts})")
logger.warning(f"⚠️ Campo opcional vacío: {field_name}")
```

**Características**:
- Datos faltantes no críticos
- Configuración subóptima
- Reintentos automáticos
- Valores por defecto aplicados

### ERROR (❌)

**Cuándo usar**: Error que impide completar una operación

```python
logger.error("❌ Error guardando apuesta (%s)", type(e).__name__)
logger.error("❌ API de Notion respondió con código %s", status_code)
logger.error("❌ Respuesta JSON no válida")
```

**Características**:
- Excepciones capturadas
- Fallos de API externas
- Validaciones fallidas
- Conservar la causa al propagar excepciones; no incluir mensajes remotos ni trazas indiscriminadamente en logs

### CRITICAL (🚨)

**Cuándo usar**: Fallo crítico que afecta todo el sistema

```python
logger.critical(f"🚨 No se pudo conectar a base de datos Notion")
logger.critical(f"🚨 Token de Telegram inválido - bot detenido")
logger.critical(f"🚨 Disco lleno - no se pueden guardar archivos")
```

**Características**:
- Sistema no puede continuar
- Requiere intervención inmediata
- Datos de configuración críticos faltantes

## 🎨 Formato Estándar

### Template General

```python
# [EMOJI OPCIONAL] [ACCIÓN] [CONTEXTO NO SENSIBLE]
logger.error("Error consultando apuestas (%s)", type(e).__name__)
```

### Emojis por Tipo

| Categoría | Emojis | Uso |
|-----------|--------|-----|
| **Éxito** | ✅ | Operación completada |
| **Proceso** | 📸 🔄 📦 📨 | En progreso |
| **Info** | ℹ️ 📊 📋 | Información general |
| **Debug** | 🔍 🔬 | Debugging |
| **Warning** | ⚠️ | Advertencias |
| **Error** | ❌ | Errores |
| **Critical** | 🚨 | Crítico |
| **Usuario** | 👤 👋 | Acciones de usuario |
| **Red** | 🌐 🔌 | Conectividad |
| **Archivo** | 💾 📁 🗑️ | Operaciones de archivo |
| **Tiempo** | ⏱️ ⏰ | Timeouts, duración |
| **Dinero** | 💰 💵 💸 | Operaciones financieras |

## 💡 Mejores Prácticas

### ✅ HACER

```python
# 1. Incluir métricas sin contenido ni nombres
logger.info("✅ Archivo subido (%s bytes)", file_size)

# 2. Usar parámetros de logging para formateo diferido
logger.error("❌ Error procesando apuesta (%s)", type(e).__name__)

# 3. Propagar la causa sin volcar su contenido en el log
# Dentro de un bloque except:
raise ProcessingError("Error procesando apuesta") from e

# 4. Loguear inicio y fin de operaciones importantes
logger.info("📸 Iniciando procesamiento de imagen")
# ... operación ...
logger.info("✅ Imagen procesada exitosamente")

# 5. Registrar eventos sin identificar al usuario
logger.info("👋 Comando de inicio recibido")
```

### ❌ NO HACER

```python
# 1. NO usar print
print("Apuesta guardada")  # ❌ Usar logger.info()

# 2. NO loguear datos sensibles
logger.info(f"Token: {NOTION_TOKEN}")  # ❌ NUNCA
logger.info(f"Password: {password}")    # ❌ NUNCA

# 3. NO loguear en bucles intensivos
for item in millions_of_items:
    logger.debug(f"Processing {item}")  # ❌ Overhead masivo

# 4. NO usar logs genéricos
logger.info("Error!")  # ❌ Sin contexto
logger.error("Something went wrong")  # ❌ Inútil

# 5. NO duplicar mensajes
logger.info("Processing...")
logger.info("Processing...")  # ❌ Redundante
```

### 🔒 Datos Sensibles

**NUNCA loguear**:
- Tokens de API (`TELEGRAM_BOT_TOKEN`, `NOTION_TOKEN`, `OPENAI_API_KEY`)
- Credenciales de usuario
- Información personal identificable (PII)
- Importes, cuotas, selecciones y contenido de tickets
- Payloads de solicitudes/respuestas, nombres de archivos y URLs firmadas
- Mensajes de excepción remotos que puedan contener cualquiera de esos datos

**Minimizar los datos desde el origen**:

```python
# ✅ CORRECTO
logger.info("🔐 Autenticación completada")
logger.info("💰 Apuesta creada")

# ❌ INCORRECTO
logger.info(f"Token completo: {api_token}")
logger.info(f"Tarjeta: {credit_card_number}")
```

No uses `str(e)`, `repr(e)`, `logger.exception` ni `exc_info=True` por defecto con errores externos. Las trazas pueden incluir respuestas privadas o URLs. Para diagnosticarlas, reproduce primero con datos sintéticos en un entorno controlado. No envíes logs sin revisar a servicios externos.

## 📂 Ejemplos por Capa

### Domain Layer

```python
# domain/entities/bet.py
logger = logging.getLogger(__name__)

class Bet:
    def validate(self):
        logger.debug("🔍 Validando apuesta")
        
        if not self.odds:
            logger.warning("⚠️ Cuota no especificada")
            
        logger.debug("✅ Validación completada")
```

### Application Layer

```python
# application/use_cases/create_bet.py
logger = logging.getLogger(__name__)

async def execute(self, dto: CreateBetDTO):
    logger.info("📝 Creando apuesta")
    
    try:
        bet_id = await self._repository.save(bet_data)
        logger.info("✅ Apuesta creada")
        return bet_id
        
    except ValidationError as e:
        logger.warning("⚠️ Validación fallida (%s)", type(e).__name__)
        raise
        
    except Exception as e:
        logger.error("❌ Error creando apuesta (%s)", type(e).__name__)
        raise
```

### Infrastructure Layer

```python
# infrastructure/notion/notion_bet_repository.py
logger = logging.getLogger(__name__)

async def save(self, bet_data: Dict) -> str:
    logger.debug("💾 Guardando apuesta en Notion")
    
    try:
        response = await asyncio.to_thread(self.client.pages.create, **request_params)
        page_id = response["id"]
        
        logger.info("✅ Apuesta guardada en Notion")
        return page_id
        
    except APIResponseError as e:
        logger.error("❌ Error de API Notion (%s)", e.code)
        raise
        
    except Exception as e:
        logger.error("❌ Error inesperado guardando apuesta (%s)", type(e).__name__)
        raise
```

### Presentation Layer

```python
# presentation/handlers/image_handler.py
logger = logging.getLogger(__name__)

async def handle(self, update: Update, context):
    logger.info("📸 Imagen recibida")
    
    try:
        await self._processor.process(update.message)
        logger.info(f"✅ Imagen procesada exitosamente")
        
    except ProcessingError as e:
        logger.error("❌ Error procesando imagen (%s)", type(e).__name__)
        await update.message.reply_text("Error procesando imagen")
```

## 🔧 Troubleshooting

### Problema: Logs duplicados

```python
# ❌ CAUSA
logger = logging.getLogger(__name__)
logger.addHandler(logging.StreamHandler())  # Duplica handlers

# ✅ SOLUCIÓN
logger = logging.getLogger(__name__)  # Sin addHandler
```

### Problema: Logs no aparecen

```python
# Consultar el nivel efectivo sin activar DEBUG global
level = logging.getLogger(__name__).getEffectiveLevel()

# Verificar que el logger tenga nombre
logger = logging.getLogger(__name__)  # ✅
logger = logging.getLogger()          # ⚠️ Root logger
```

### Problema: Logs muy verbosos en producción

```python
# Configurar por módulo
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)
logging.getLogger('telegram').setLevel(logging.WARNING)
logging.getLogger('infrastructure').setLevel(logging.INFO)
```

## 📈 Monitoring en Producción

### Análisis de Logs

```powershell
# Ver solo errores
Select-String -Path .\bot.log -Pattern 'ERROR|CRITICAL'

# Ver últimas 50 líneas
Get-Content .\bot.log -Tail 50

# Seguir logs en tiempo real
Get-Content .\bot.log -Tail 50 -Wait
```

### Métricas Clave

```powershell
# Contar líneas de error, sin identificar usuarios
(Select-String -Path .\bot.log -Pattern 'ERROR|CRITICAL' | Measure-Object).Count

# Registros de guardado; no equivale a una métrica de negocio sin deduplicación
(Select-String -Path .\bot.log -Pattern 'Apuesta guardada exitosamente' | Measure-Object).Count
```

## 🎯 Checklist de Logging

Al implementar nueva funcionalidad, verificar:

- [ ] Logger inicializado: `logger = logging.getLogger(__name__)`
- [ ] Nivel apropiado usado (DEBUG/INFO/WARNING/ERROR/CRITICAL)
- [ ] Emoji opcional; el diagnóstico no depende de él
- [ ] Contexto suficiente (operación, tipo de error, métricas agregadas)
- [ ] NO se loguean datos sensibles
- [ ] Excepciones y trazas no exponen contenido privado
- [ ] Pruebas con marcadores sintéticos verifican que los datos privados no aparecen
- [ ] Mensajes son claros y accionables
- [ ] Formato consistente con el resto del proyecto

---

**Mantenido por**: Equipo de Desarrollo
