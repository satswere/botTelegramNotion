"""
Notion Bet Repository

Implementa IBetRepository para persistencia en Notion.
Maneja errores de API y proporciona logging detallado.
"""

import asyncio
import json
import logging
from typing import Dict, Any, Optional, List
from notion_client import Client
from notion_client.errors import APIResponseError
from domain.entities import Bet
from domain.services import BetEnrichmentService, BetValidator
from domain.value_objects import BetStatus
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

logger = logging.getLogger(__name__)


class NotionRepositoryError(Exception):
    """Error específico del repositorio Notion."""

    pass


class NotionBetRepository:
    """Repositorio de apuestas usando Notion como backend"""

    def __init__(self, notion_client: Client, database_id: str, tipster_database_id: Optional[str] = None):
        self.client = notion_client
        self.database_id = database_id
        self.tipster_database_id = tipster_database_id  # ID de la base de datos de Tipsters (opcional)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(APIResponseError),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def save(self, bet_data: Bet | Dict[str, Any]) -> str:
        """
        Guarda una apuesta en Notion.

        Args:
            bet_data: Datos de la apuesta a guardar (puede ser Dict o Bet entity)

        Returns:
            ID de la página creada en Notion

        Raises:
            NotionRepositoryError: Si falla la creación
        """
        try:
            logger.debug("Guardando apuesta en Notion")
            # El mapeo puede consultar y crear tipsters mediante el cliente sincrono.
            properties = await asyncio.to_thread(self._map_to_notion_properties, bet_data)

            response = await asyncio.to_thread(
                self.client.pages.create,
                parent={"database_id": self.database_id}, properties=properties
            )

            if isinstance(response, dict) and "id" in response:
                page_id = response["id"]
                logger.info(f"Apuesta guardada exitosamente: {page_id}")
                return page_id
            else:
                error_msg = "Respuesta inesperada de Notion API"
                logger.error(error_msg)
                raise NotionRepositoryError(error_msg)

        except ValueError:
            logger.warning("Datos de apuesta invalidos; no se guardaron en Notion")
            raise
        except APIResponseError as e:
            logger.error("Error de API de Notion (%s)", e.code)
            raise NotionRepositoryError("Error de Notion API") from e
        except Exception as e:
            logger.error("Error inesperado guardando apuesta (%s)", type(e).__name__)
            raise NotionRepositoryError("Error guardando apuesta") from e

    async def find_by_id(self, bet_id: str) -> Optional[Dict[str, Any]]:
        """
        Busca una apuesta por ID.

        Args:
            bet_id: ID de la página de Notion

        Returns:
            Datos de la apuesta o None si no existe
        """
        try:
            logger.debug(f"Buscando apuesta: {bet_id}")
            response = await asyncio.to_thread(self.client.pages.retrieve, bet_id)
            if response:
                logger.info(f"Apuesta encontrada: {bet_id}")
                return self._map_from_notion_page(response)
            return None
        except APIResponseError as e:
            if e.code == "object_not_found":
                logger.warning(f"Apuesta no encontrada: {bet_id}")
                return None
            logger.error("Error de API buscando apuesta (%s)", e.code)
            raise NotionRepositoryError("Error buscando apuesta") from e
        except Exception as e:
            logger.error("Error inesperado buscando apuesta (%s)", type(e).__name__)
            raise NotionRepositoryError("Error buscando apuesta") from e

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(APIResponseError),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    async def update_status(self, bet_id: str, new_status: str) -> bool:
        """
        Actualiza el estado de una apuesta.

        Args:
            bet_id: ID de la apuesta
            new_status: Nuevo estado

        Returns:
            True si se actualizó correctamente

        Raises:
            NotionRepositoryError: Si falla la actualización
        """
        status = BetStatus.from_string(new_status)
        if status is None:
            logger.warning("Estado de apuesta invalido; no se actualizo Notion")
            raise ValueError("Invalid bet status")
        try:
            logger.debug(f"Actualizando estado de {bet_id} a {new_status}")
            await asyncio.to_thread(
                self.client.pages.update,
                page_id=bet_id,
                properties={"Resultado": {"select": {"name": status.display_name}}},
            )
            logger.info(f"Estado actualizado: {bet_id} -> {new_status}")
            return True
        except APIResponseError as e:
            logger.error("Error de API actualizando estado (%s)", e.code)
            raise NotionRepositoryError("Error actualizando estado") from e
        except Exception as e:
            logger.error("Error inesperado actualizando estado (%s)", type(e).__name__)
            raise NotionRepositoryError("Error actualizando estado") from e

    async def _find_or_create_tipster(self, tipster_name: str) -> Optional[str]:
        """
        Busca un tipster por nombre en la base de datos de Tipsters.
        Si no existe y hay tipster_database_id configurado, lo crea.
        
        Args:
            tipster_name: Nombre del tipster a buscar/crear
            
        Returns:
            ID de la página del tipster o None si no se puede crear/encontrar
        """
        if not self.tipster_database_id:
            logger.warning("No hay tipster_database_id configurado, no se puede vincular tipster")
            return None
            
        try:
            # Buscar tipster existente por nombre
            logger.debug("Buscando tipster")
            response = await asyncio.to_thread(
                self.client.databases.query,
                database_id=self.tipster_database_id,
                filter={
                    "property": "Nombre",  # Asume que la columna se llama "Nombre"
                    "title": {
                        "equals": tipster_name
                    }
                }
            )
            
            results = response.get("results", [])
            if results:
                tipster_id = results[0]["id"]
                logger.info("Tipster encontrado")
                return tipster_id
            
            # Si no existe, crear nuevo tipster
            logger.debug("Creando nuevo tipster")
            new_tipster = await asyncio.to_thread(
                self.client.pages.create,
                parent={"database_id": self.tipster_database_id},
                properties={
                    "Nombre": {  # Asume que la columna se llama "Nombre"
                        "title": [{"text": {"content": tipster_name}}]
                    }
                }
            )
            
            tipster_id = new_tipster["id"]
            logger.info("Tipster creado")
            return tipster_id
            
        except Exception as e:
            logger.error("Error buscando/creando tipster (%s)", type(e).__name__)
            return None
    
    def _find_or_create_tipster_sync(self, tipster_name: str) -> Optional[str]:
        """
        Versión síncrona de find_or_create_tipster para usar en _map_to_notion_properties.
        Detecta automáticamente el nombre de la propiedad title.
        
        Args:
            tipster_name: Nombre del tipster a buscar/crear
            
        Returns:
            ID de la página del tipster o None si no se puede crear/encontrar
        """
        if not self.tipster_database_id:
            logger.warning("tipster_database_id no configurado")
            return None
            
        try:
            # Primero, obtener info de la base de datos para encontrar la propiedad title
            db_info = self.client.databases.retrieve(database_id=self.tipster_database_id)
            title_property_name = None
            
            for prop_name, prop_info in db_info.get("properties", {}).items():
                if prop_info.get("type") == "title":
                    title_property_name = prop_name
                    break
            
            if not title_property_name:
                logger.error("No se encontró propiedad title en la base de Tipsters")
                return None
            
            # Buscar tipster existente
            response = self.client.databases.query(
                database_id=self.tipster_database_id,
                filter={
                    "property": title_property_name,
                    "title": {
                        "equals": tipster_name
                    }
                }
            )
            
            results = response.get("results", [])
            
            if results:
                tipster_id = results[0]["id"]
                logger.info("Tipster encontrado")
                return tipster_id
            
            # Si no existe, crear nuevo tipster
            new_tipster = self.client.pages.create(
                parent={"database_id": self.tipster_database_id},
                properties={
                    title_property_name: {
                        "title": [{"text": {"content": tipster_name}}]
                    }
                }
            )
            
            tipster_id = new_tipster["id"]
            logger.info("Tipster creado")
            return tipster_id
            
        except Exception as e:
            logger.error("Error buscando/creando tipster (%s)", type(e).__name__)
            return None

    async def find_all(
        self, limit: int = 10, offset: int = 0, status: Optional[str] = None
    ) -> list[Dict[str, Any]]:
        """Recupera apuestas paginadas; propaga los errores de consulta."""
        if limit <= 0 or offset < 0:
            raise ValueError("limit debe ser positivo y offset no negativo")

        try:
            query_params: Dict[str, Any] = {
                "database_id": self.database_id,
            }

            if status:
                query_params["filter"] = {
                    "property": "Resultado",
                    "select": {"equals": status},
                }

            results = []
            remaining_offset = offset
            seen_cursors = set()
            while len(results) < limit:
                query_params["page_size"] = min(100, remaining_offset + limit - len(results))
                response = await asyncio.to_thread(self.client.databases.query, **query_params)
                pages = response.get("results", [])
                page_offset = min(remaining_offset, len(pages))
                remaining_offset -= page_offset
                for page in pages[page_offset:]:
                    bet = self._map_from_notion_page(page)
                    if bet:
                        results.append(bet)
                    if len(results) == limit:
                        break

                if len(results) == limit or not response.get("has_more", False):
                    break
                cursor = self._get_next_cursor(response, seen_cursors)
                seen_cursors.add(cursor)
                query_params["start_cursor"] = cursor

            return results

        except Exception as e:
            logger.error("Error consultando apuestas (%s)", type(e).__name__)
            raise NotionRepositoryError("Error consultando apuestas") from e

    @staticmethod
    def _get_next_cursor(response: Dict[str, Any], seen_cursors: set[str]) -> str:
        cursor = response.get("next_cursor")
        if not isinstance(cursor, str) or not cursor or cursor in seen_cursors:
            raise NotionRepositoryError("Cursor de paginacion de Notion invalido")
        return cursor

    @staticmethod
    def _parse_analysis(bet_data: Dict[str, Any]) -> Dict[str, Any]:
        analyzed_data = bet_data.get("analyzed_data", {})
        if isinstance(analyzed_data, str):
            try:
                analyzed_data = json.loads(
                    analyzed_data.replace("```json", "").replace("```", "").strip()
                )
            except (ValueError, TypeError):
                raise ValueError("Invalid analysis JSON") from None
        if not isinstance(analyzed_data, dict):
            raise ValueError("Analysis must be a JSON object")
        return analyzed_data

    @staticmethod
    def _normalize_bet(bet_data: Dict[str, Any], analyzed_data: Dict[str, Any]) -> Bet:
        analysis = analyzed_data.copy()
        aliases = {
            "Evento": ("event", "title", "evento"),
            "Cuota": ("odds", "cuota"),
            "Monto_Apostado": ("amount", "monto"),
            "Estado_Apuesta": ("status",),
            "Fecha_Evento": ("event_date",),
            "currency": ("currency",),
        }
        for field, keys in aliases.items():
            for key in keys:
                if key in bet_data:
                    analysis[field] = bet_data[key]
                    break
        bet = Bet()
        bet.update_from_analysis(analysis)
        return bet

    @staticmethod
    def _optional_analysis_text(analysis: Dict[str, Any], field: str) -> Optional[str]:
        value = analysis.get(field)
        if value is None:
            return None
        if not isinstance(value, str):
            logger.warning("Campo opcional %s ignorado: se esperaba texto", field)
            return None
        value = value.strip()
        if value.casefold() in {"", "no especificado", "no identificado"}:
            return None
        return value

    @staticmethod
    def _build_rich_text(text: str) -> List[Dict[str, Any]]:
        if len(text) > 2000 * 100:
            raise ValueError("Text exceeds the Notion rich_text limit (200000 characters)")
        return [{"text": {"content": text[start:start + 2000]}} for start in range(0, len(text), 2000)]

    def _map_to_notion_properties(self, bet_data: Bet | Dict[str, Any]) -> Dict[str, Any]:
        """Valida los datos antes de mapearlos o realizar operaciones de Notion."""
        if isinstance(bet_data, Bet):
            bet = bet_data
            bet_data = self._bet_to_dict(bet)
            analyzed_data = self._parse_analysis(bet_data)
        else:
            analyzed_data = self._parse_analysis(bet_data)
            bet = self._normalize_bet(bet_data, analyzed_data)
        BetValidator.validate_or_raise(bet)
        if bet.stake is None or bet.odds is None:
            raise ValueError("Stake and odds are required")

        event = bet.event
        
        # Buscar Mercado y Selección (en mayúsculas y minúsculas para compatibilidad)
        market = (
            analyzed_data.get("Mercado") 
            or analyzed_data.get("mercado") 
            or bet_data.get("market", "No especificado")
        )
        selection = (
            analyzed_data.get("Seleccion") 
            or analyzed_data.get("seleccion") 
            or bet_data.get("selection", "No especificado")
        )
        
        odds = float(bet.odds.value)
        amount = float(bet.stake.amount)

        # TIPO DE APUESTA: Simple si 1 apuesta, Combinada si más de 1
        numero_apuestas = analyzed_data.get("Numero_Apuestas", 1)
        try:
            num_bets = int(numero_apuestas)
        except (ValueError, TypeError):
            num_bets = 1
        
        bet_type = "Simple" if num_bets == 1 else "Combinada"
        
        deporte = self._optional_analysis_text(analyzed_data, "Deporte") or "No identificado"
        sport_option = {
            "baloncesto": "Basketball", "basketball": "Basketball",
            "fútbol": "Futbol", "futbol": "Futbol", "soccer": "Futbol", "football": "Futbol",
            "tenis": "Tennis", "tennis": "Tennis",
        }.get(deporte.casefold())
        if sport_option is None and deporte != "No identificado":
            logger.warning("Deporte fuera del catalogo de Notion; conservado en Mercado")

        liga = self._optional_analysis_text(analyzed_data, "Liga")
        if liga is None:
            liga = BetEnrichmentService().determine_league(deporte, event)
        if liga.casefold() == "nba":
            liga = "NBA"
        elif liga != "No identificado":
            logger.warning("Liga fuera del catalogo de Notion; conservada en Mercado")
        ticket_created = self._optional_analysis_text(analyzed_data, "Fecha_Creacion_Ticket")

        estado = bet.status.display_name
        
        # TIPSTER: "Personal" si no es reenvío
        is_forwarded = bet_data.get("message_metadata") and bet_data.get("message_metadata", {}).get("is_forwarded", False)
        if is_forwarded:
            # Obtener nombre del tipster del forward_metadata
            forward_meta = bet_data.get("message_metadata", {})
            tipster = (
                forward_meta.get("origin_display_name")
                or forward_meta.get("origin_sender_name")
                or forward_meta.get("origin_chat_title")
                or "Desconocido"
            )
        else:
            tipster = "Personal"
        
        # Agregar información de liga en el nombre del evento si es NBA
        event_with_league = f"[{liga}] {event}" if liga == "NBA" else event

        # Detectar casa de apuestas desde datos analizados o usar default
        casa_apuestas = analyzed_data.get("Casa_Apuestas", "")
        if not casa_apuestas or casa_apuestas == "No especificado":
            casa_apuestas = bet_data.get("bookmaker", "bet365")
        
        # Construir propiedades base (solo las que existen en la base de datos)
        properties = {
            "Evento / Selección": {
                "title": self._build_rich_text(event_with_league)
            },
            "Resultado": {"select": {"name": estado}},
            "Casa de apuestas": {
                "select": {"name": casa_apuestas}
            },
            "Tipo de apuesta": {"select": {"name": bet_type}},
            "Seleccion": {"rich_text": self._build_rich_text(selection)},
            "Cuota": {"number": odds},
            "Importe apostado": {"number": amount},
        }
        if bet.event_date is not None:
            properties["Fecha"] = {"date": {"start": bet.event_date.isoformat()}}
        if sport_option:
            properties["Deporte"] = {"select": {"name": sport_option}}
        if liga == "NBA":
            properties["Liga / Competición"] = {"select": {"name": liga}}
        
        # Agregar información adicional en el campo Mercado
        info_adicional = f"\n\n📊 Deporte: {deporte}\n🏆 Liga: {liga}"
        if ticket_created:
            info_adicional += f"\nCreación del ticket: {ticket_created}"
        
        market_completo = f"{market}{info_adicional}"
        file_reference = ""

        # Agregar archivo en el campo "Captura / Comprobante"
        file_upload_id = bet_data.get("file_upload_id")
        filename = bet_data.get("filename", "image.jpg")
        
        if file_upload_id:
            # Usar file_upload_id (proceso de 3 pasos completado)
            properties["Captura / Comprobante"] = {
                "files": [
                    {
                        "type": "file_upload",
                        "file_upload": {"id": file_upload_id},
                        "name": filename,
                    }
                ]
            }
            logger.debug(f"Archivo adjunto con file_upload_id: {file_upload_id}")
        elif filename:
            # Si no hay file_upload_id, agregar referencia en el mercado
            file_reference = f"\n📎 Archivo: {filename}"
            logger.debug(f"Archivo referenciado en Mercado: {filename}")

        # Validar también el texto de respaldo antes de crear un Tipster remoto.
        properties["Mercado"] = {"rich_text": self._build_rich_text(
            f"{market_completo}\n👤 Tipster: {tipster}{file_reference}"
        )}
        if self.tipster_database_id:
            linked_market = self._build_rich_text(f"{market_completo}{file_reference}")
            try:
                tipster_id = self._find_or_create_tipster_sync(tipster)
                if tipster_id:
                    properties["Tipster"] = {"relation": [{"id": tipster_id}]}
                    properties["Mercado"]["rich_text"] = linked_market
                    logger.info("Tipster vinculado")
            except Exception as e:
                logger.error("Error al vincular tipster (%s)", type(e).__name__)
        return properties

    def _map_from_notion_page(self, page: Dict[str, Any]) -> Dict[str, Any]:
        """Mapea una página de Notion a diccionario de apuesta"""
        try:
            props = page.get("properties", {})

            # Extraer título
            title_prop = props.get("Evento / Selección", {})
            title = "".join(item["text"]["content"] for item in title_prop.get("title", []))

            # Extraer otros campos
            return {
                "id": page.get("id"),
                "event": title,
                "status": self._extract_select(props.get("Resultado")),
                "bookmaker": self._extract_select(props.get("Casa de apuestas")),
                "bet_type": self._extract_select(props.get("Tipo de apuesta")),
                "league": self._extract_select(props.get("Liga / Competición")),
                "sport": self._extract_select(props.get("Deporte")),
                "tipster_ids": [item["id"] for item in props.get("Tipster", {}).get("relation", [])],
                "market": self._extract_rich_text(props.get("Mercado")),
                "selection": self._extract_rich_text(props.get("Seleccion")),
                "odds": props.get("Cuota", {}).get("number", 0),
                "amount": props.get("Importe apostado", {}).get("number", 0),
                "created_at": page.get("created_time"),
                "event_date": (props.get("Fecha", {}).get("date") or {}).get("start"),
            }
        except Exception as e:
            logger.error("Error mapeando pagina de Notion (%s)", type(e).__name__)
            raise NotionRepositoryError("Error mapeando pagina de Notion") from e

    def _extract_select(self, prop: Optional[Dict]) -> str:
        """Extrae valor de propiedad select"""
        if prop and prop.get("select"):
            return prop["select"].get("name", "")
        return ""

    def _extract_rich_text(self, prop: Optional[Dict]) -> str:
        """Extrae valor de propiedad rich_text"""
        if prop and prop.get("rich_text"):
            return "".join(item["text"]["content"] for item in prop["rich_text"])
        return ""

    def _bet_to_dict(self, bet: Bet) -> Dict[str, Any]:
        """
        Convierte un objeto Bet a diccionario compatible con _map_to_notion_properties.
        
        Args:
            bet: Objeto Bet del dominio
            
        Returns:
            Diccionario con datos de la apuesta
        """
        result = {
            "event": bet.event,
            "bet_type": bet.bet_type,
            "status": bet.status.display_name,
            "bookmaker": "bet365",  # Default
            "odds": bet.odds.value if bet.odds else None,
            "amount": bet.stake.amount if bet.stake else None,
            "currency": bet.stake.currency if bet.stake else None,
            "event_date": bet.event_date.isoformat() if bet.event_date else None,
            "message_metadata": bet.forward_metadata.to_dict() if bet.forward_metadata else None,
            "analyzed_data": bet.raw_analysis if bet.raw_analysis is not None else {},
        }
        if bet.primary_image:
            result["filename"] = bet.primary_image.filename
            result["file_upload_id"] = bet.primary_image.notion_file_id
        
        return result
