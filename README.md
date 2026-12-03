# Bot Telegram → Notion | Arquitectura Hexagonal

Bot de Telegram que recibe imágenes de tickets de apuestas, las analiza con IA (OpenAI Vision) y las registra automáticamente en una base de datos Notion.

![Python](https://img.shields.io/badge/Python-3-blue)
![Architecture](https://img.shields.io/badge/Architecture-Hexagonal-green)
![Tests](https://img.shields.io/badge/Tests-locales-success)
![License](https://img.shields.io/badge/License-MIT-yellow)

## ✨ Características

### 🎯 Funcionalidades Principales

- ✅ **Análisis Automático con IA**: OpenAI GPT-4 Vision extrae 14 campos de tickets de apuestas
- ✅ **Integración Completa con Notion**: Creación de registros con archivos adjuntos reales
- ✅ **Integridad de Datos**: Validación antes de crear la apuesta, fechas opcionales y origen del reenvío preservado
- ✅ **Cola de Procesamiento**: Recepción de múltiples imágenes y procesamiento secuencial
- ✅ **Arquitectura Limpia**: Clean Architecture con separación clara de capas
- ✅ **Pruebas Automatizadas**: Flujos locales con mocks e integraciones reales opt-in
- ✅ **Logging Profesional**: Sistema de logs estructurado y detallado

### 📊 Campos Extraídos Automáticamente

1. **ID_Ticket** - Identificador del ticket
2. **Deporte** - Deporte del evento (Fútbol, Baloncesto, etc.)
3. **Evento** - Nombre del partido (ej: "Lakers vs Celtics")
4. **Mercado** - Tipo de apuesta (Ganador, Over/Under, etc.)
5. **Selección** - Opción apostada
6. **Cuota** - Cuota decimal
7. **Monto_Apostado** - Importe con símbolo de moneda
8. **Ganancia_Potencial** - Retorno bruto potencial, incluido el importe apostado
9. **Estado_Apuesta** - Pendiente/Ganada/Perdida/Anulada/Cashout
10. **Numero_Apuestas** - Simple (1) o Combinada (2+)
11. **Fecha_Evento** - Fecha del evento, opcional (ISO 8601 o DD/MM/AAAA)
12. **Casa_Apuestas** - Nombre de la casa de apuestas
13. **Liga** - Liga o competición visible; varias ligas se conservan en un solo texto
14. **Fecha_Creacion_Ticket** - Fecha y hora de creación tal como aparecen en el ticket, sin completar datos ausentes

### Integridad antes del registro

- El análisis debe ser un objeto JSON válido. Se exigen evento, importe positivo (0.01–1,000,000) y cuota finita (1.01–1000). Los datos inválidos producen un error, no una apuesta con valores inventados.
- `Ganancia_Potencial` representa el **retorno bruto**; el dominio y la respuesta al usuario usan **beneficio neto** (retorno menos importe). Si falta el retorno, se calcula a partir del importe y la cuota. Si el retorno extraído no es interpretable, es menor al importe o difiere más de 0.01 del cálculo esperado, se usa el cálculo teórico y se registra una advertencia, conservando el análisis original. Se siguen rechazando monedas distintas y entidades inconsistentes creadas fuera de esta normalización. El beneficio potencial no representa el pago real de una apuesta liquidada.
- Sin moneda explícita se usa EUR; un retorno sin moneda hereda la del importe apostado. El campo numérico de Notion no almacena por separado la moneda.
- Sin fecha reconocida se omite `Fecha` en Notion. Una fecha extraída inválida genera una advertencia sin bloquear el registro ni sustituirse por la fecha actual; si ya existía una fecha válida, se conserva.
- `Fecha` corresponde al evento, no a la creación del ticket. `Fecha_Creacion_Ticket` se conserva como texto en `Mercado` (por ejemplo, `29/nov (18:39)`), sin inventar el año. `Created time` lo genera Notion y corresponde a la creación de la página. Antes se rellenaba `Fecha` con el día de procesamiento; ese valor no demostraba la fecha del ticket.
- Los selects usan el catálogo actual: `Deporte` admite `Basketball`, `Futbol` y `Tennis`; `Liga / Competición`, `NBA`. Una liga explícita tiene prioridad sobre la inferencia por equipos. Las clasificaciones fuera de este catálogo se conservan en `Mercado` con una advertencia, sin crear opciones nuevas. La ausencia de clasificación opcional no impide guardar; un tipo de dato incorrecto genera una advertencia.
- El análisis solicita todos los eventos, mercados y selecciones de las combinadas, y `Mixto` cuando hay varios deportes. Los textos de evento, selección y mercado se dividen en fragmentos de hasta 2000 caracteres para no truncarlos; si superan 100 fragmentos por propiedad, se rechazan antes de crear la apuesta o el Tipster.
- Un estado desconocido se rechaza. Ganada, Perdida, Anulada y Cashout son estados finales para el caso de uso de actualización.
- El reenvío conserva su origen para vincular el Tipster; un mensaje propio usa `Personal`. Véase [la configuración de Tipster](docs/TIPSTER_RELATION_SETUP.md).

Esta validación precede a la creación de la apuesta y del Tipster. La imagen se sube antes del análisis; un análisis rechazado todavía puede dejar un archivo subido sin apuesta asociada.

Los cambios requieren reiniciar la instancia del bot que esté en ejecución. No rellenan automáticamente registros anteriores ni modifican el esquema de Notion. Una vista filtrada por liga o un calendario basado en `Fecha` puede ocultar registros sin esos valores; una confirmación de guardado no garantiza su inclusión en todas las vistas.

## 🏗️ Arquitectura

### Clean Architecture (Hexagonal)

```text
┌─────────────────────────────────────────────────────────────┐
│                     PRESENTATION                             │
│                   (Telegram Handlers)                        │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────┴─────────────────────────────────────┐
│                     APPLICATION                              │
│              (Use Cases & Orchestration)                     │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────┴─────────────────────────────────────┐
│                       DOMAIN                                 │
│               (Business Logic & Entities)                    │
└───────────────────────┬─────────────────────────────────────┘
                        │
┌───────────────────────┴─────────────────────────────────────┐
│                   INFRASTRUCTURE                             │
│         (Notion, Telegram, OpenAI, Storage)                  │
└─────────────────────────────────────────────────────────────┘
```

**Beneficios**:
- 🔒 Lógica de negocio independiente de frameworks
- 🧪 Alta testabilidad con mocks
- 🔄 Fácil intercambio de adaptadores (ej: cambiar de Notion a Airtable)
- 📖 Código mantenible y legible

## 🚀 Inicio Rápido

### 1. Instalación

Entorno local verificado durante la auditoría: Windows y Python 3.13.0. Esto no certifica otras versiones de Python ni todas las combinaciones de dependencias.

```powershell
# Clonar el repositorio
git clone https://github.com/satswere/botTelegramNotion.git
Set-Location botTelegramNotion

# Instalar dependencias
python -m pip install -r requirements.txt
```

### 2. Configuración

Copia [.env.example](.env.example) a `.env` si todavía no existe y configura estos valores. No publiques credenciales ni el archivo `.env`.

```env
# Tokens requeridos
TELEGRAM_BOT_TOKEN=tu_telegram_bot_token_aqui
NOTION_TOKEN=tu_notion_token_aqui
OPENAI_API_KEY=tu_openai_api_key_aqui
OPENAI_API_URL=https://tu-endpoint-completo-de-analisis
API_VERSION=tu_modelo_o_version_segun_endpoint
NOTION_DATABASE_ID=tu_database_id_aqui

# Opcional
TIPSTER_DATABASE_ID=tu_database_id_de_tipsters
```

`OPENAI_API_URL` debe contener el endpoint completo. En la implementación actual, `API_VERSION` se usa como modelo para Responses y como parámetro `api-version` para Chat Completions; debe corresponder al endpoint configurado. `ENVIRONMENT` y `LOG_LEVEL` no modifican la configuración de logging actual.

Para Azure Responses, `API_VERSION` debe ser el **nombre exacto del despliegue** en el recurso indicado por `OPENAI_API_URL`, que puede diferir del nombre del modelo en el catálogo. Un error 404 puede indicar un endpoint incorrecto o un despliegue inexistente en ese recurso.

### 3. Ejecutar el Bot

```powershell
python main.py
```

El arranque comprueba conexiones reales con Telegram, Notion y el proveedor de IA. El procesamiento sube las imágenes y crea registros en Notion.

La comprobación de IA envía una solicitud de texto con la misma configuración, autenticación y formato de API usados durante el procesamiento. Una respuesta HTTP distinta de 200 detiene el arranque; no se considera una conexión válida.

### 4. Tests

```powershell
# Suite local: desactiva explícitamente las escrituras de integración
$env:RUN_NOTION_INTEGRATION = '0'
python -m pytest tests -q

# Cobertura de las capas y el punto de entrada
python -m pytest tests --cov=domain --cov=application --cov=infrastructure --cov=presentation --cov=main --cov-report=term
```

La suite local incluye regresiones de validación, retorno bruto/beneficio neto, fechas, estados y reenvíos hasta el mapeo de Notion. Los comandos anteriores muestran el recuento y la cobertura de la versión ejecutada; los dobles de prueba no validan las APIs reales. No se ha construido la imagen Docker ni certificado otros entornos.

Las integraciones reales requieren habilitación explícita y credenciales independientes. **Crean páginas y no las eliminan automáticamente**: utiliza exclusivamente una base desechable con el esquema esperado. Configura `NOTION_TEST_TOKEN` y `NOTION_TEST_DATABASE_ID` en el entorno de la terminal, sin guardar secretos en scripts ni en el repositorio.

```powershell
# Solo tras configurar las credenciales y verificar la base desechable
$env:RUN_NOTION_INTEGRATION = '1'
try {
    python -m pytest tests\integration -m integration -v
} finally {
    $env:RUN_NOTION_INTEGRATION = '0'
}
```

La fixture rechaza un ID igual a `NOTION_DATABASE_ID`, incluso con diferencias de mayúsculas o guiones. No puede identificar otras bases de producción: verificar el destino sigue siendo obligatorio. Sin opt-in o sin credenciales de prueba, las integraciones se omiten.

## 💬 Uso

### Comandos Telegram

- `/start` - Iniciar el bot
- `/help` - Ver ayuda
- `/status` - Ver estadísticas

`/status` consulta un lote de hasta 10 registros, no el histórico completo ni estadísticas filtradas por usuario. Define los permisos de uso antes de compartir el bot con usuarios no autorizados.

### Procesamiento de Apuestas

1. Envía una **imagen** de tu ticket
2. El bot **analiza** con IA (OpenAI GPT-4 Vision)
3. **Extrae** todos los campos automáticamente
4. **Crea registro** en Notion con imagen adjunta
5. **Responde** con detalles completos

**Extracto de respuesta** (importe $100, cuota 2.50, retorno bruto $250):

```text
✅ Apuesta procesada exitosamente!

⚽ Evento: Real Madrid vs Barcelona
🎲 Tipo: Ganador Partido
📊 Cuota: 2.50
💰 Importe: $100.00
💎 Ganancia potencial: $150.00
🔄 Estado: Pendiente
```

## 📁 Estructura del Proyecto

```text
botTelegramNotion/
├── main.py                        # 🚀 Punto de entrada principal
│
├── domain/                        # 🎯 Lógica de negocio
│   ├── entities/                  # Entidades (Bet)
│   ├── value_objects/             # Value Objects (Money, BetStatus)
│   ├── repositories/              # Interfaces de repositorios
│   └── services/                  # Servicios de dominio
│
├── application/                   # 🔄 Casos de uso
│   ├── use_cases/                 # Use cases
│   │   ├── create_bet.py
│   │   ├── process_bet_image.py
│   │   └── update_bet_status.py
│   ├── orchestration/             # Orquestación
│   │   ├── message_processor.py
│   │   └── command_orchestrator.py
│   └── dtos/                      # Data Transfer Objects
│
├── infrastructure/                # 🔌 Adaptadores externos
│   ├── notion/                    # Notion API
│   ├── openai/                    # OpenAI Vision
│   ├── telegram/                  # Telegram API
│   └── storage/                   # File storage
│
├── presentation/                  # 🎨 Handlers de Telegram
│   └── handlers/
│       ├── start_handler.py
│       ├── help_handler.py
│       ├── status_handler.py
│       └── image_handler.py
│
├── tests/                         # 🧪 Pruebas locales e integraciones opt-in
│   ├── unit/
│   └── integration/
│
├── docs/                          # 📚 Documentación
│   ├── LOGGING.md                 # Guía de logging
│   ├── TIPSTER_RELATION_SETUP.md  # Configuración de Tipster
│   └── RELEASE_NOTES_v2.0.0.md    # Notas de versión
│
├── scripts/                       # 🛠️ Scripts de desarrollo
│   ├── debug_openai_response.py   # Debug de extracción OpenAI
│   └── validate_extraction.py     # Validación de flujo completo
│
├── storage/                       # 📦 Archivos temporales
│   └── images/                    # Imágenes temporales
│
├── CONTRIBUTING.md                # Guía de desarrollo
├── CHANGELOG.md                   # Historial de cambios
├── requirements.txt               # Dependencias
└── pytest.ini                     # Config de tests
```

## 🔧 Desarrollo

### Logs Profesionales

El punto de entrada configura nivel INFO, consola y [bot.log](bot.log) en el directorio de trabajo, con codificación UTF-8. Los loggers `httpx` y `httpcore` se limitan a WARNING para evitar registrar URLs con tokens. Esto no garantiza que todos los demás módulos omitan datos sensibles.

```powershell
# Ver logs en tiempo real
Get-Content .\bot.log -Tail 50 -Wait

# Filtrar por nivel
Select-String -Path .\bot.log -Pattern 'ERROR|CRITICAL'
```

Ver [docs/LOGGING.md](docs/LOGGING.md) para guía completa.

### Convenciones de Código

- **Clean Architecture**: Separación estricta de capas
- **Type Hints**: En todas las funciones
- **Docstrings**: Formato Google style
- **Tests**: Objetivo de cobertura 85%; medir con el comando de cobertura anterior
- **Commits**: Conventional Commits

Ver [CONTRIBUTING.md](CONTRIBUTING.md) para guía completa de desarrollo.

## 📚 Documentación

- [CONTRIBUTING.md](CONTRIBUTING.md) - Guía de desarrollo
- [docs/LOGGING.md](docs/LOGGING.md) - Sistema de logging
- [CHANGELOG.md](CHANGELOG.md) - Historial de cambios

## 🤝 Contribuir

Ver [CONTRIBUTING.md](CONTRIBUTING.md) para instrucciones detalladas.

## 📄 Licencia

MIT License - Proyecto de código abierto

## 👤 Autor

**satswere**

---

⭐ **Si este proyecto te ayudó, dale una estrella en GitHub!**