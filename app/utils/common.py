import uuid
import random
import string
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from decimal import Decimal, ROUND_HALF_UP


def generate_uuid() -> str:
    return str(uuid.uuid4())


def generate_random_string(length: int = 8) -> str:
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choices(chars, k=length))


def generate_order_no(prefix: str = "") -> str:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_part = generate_random_string(6)
    return f"{prefix}{timestamp}{random_part}"


def round_decimal(value: float, places: int = 2) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(f'0.{"0" * places}'), rounding=ROUND_HALF_UP)


def format_datetime(dt: Optional[datetime], fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    if not dt:
        return ""
    return dt.strftime(fmt)


def format_date(dt: Optional[datetime], fmt: str = "%Y-%m-%d") -> str:
    if not dt:
        return ""
    return dt.strftime(fmt)


def parse_date(date_str: str, fmt: str = "%Y-%m-%d") -> Optional[datetime]:
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str, fmt)
    except ValueError:
        return None


def parse_datetime(datetime_str: str, fmt: str = "%Y-%m-%d %H:%M:%S") -> Optional[datetime]:
    if not datetime_str:
        return None
    try:
        return datetime.strptime(datetime_str, fmt)
    except ValueError:
        return None


def get_date_range(days: int = 7) -> Tuple[datetime, datetime]:
    end = datetime.now()
    start = end - timedelta(days=days)
    return start, end


def paginate_data(items: List[Any], page: int = 1, page_size: int = 20) -> Dict[str, Any]:
    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = items[start:end]
    return {
        "items": page_items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    import math
    R = 6371.0
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)
    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def calculate_loss_rate(initial_weight: float, final_weight: float) -> float:
    if initial_weight <= 0:
        return 0.0
    return (initial_weight - final_weight) / initial_weight
