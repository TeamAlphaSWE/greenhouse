from __future__ import annotations
from datetime import datetime, timezone
from bson import ObjectId
from app.repository import Repository
class SensorDataRepository(Repository):
    collection_name = "sensor_data"

    def find_by_sensor_id(self, sensor_id: str) -> list[dict]:
        oid = self._to_object_id(sensor_id)
        if oid is None:
            return []
        return self.find({"sensor_id": oid}, sort=[("timestamp", 1)])

    def find_since(self, sensor_id: str, since: datetime) -> list[dict]:
        oid = self._to_object_id(sensor_id)
        if oid is None:
            return []
        return self.find({"sensor_id": oid, "timestamp": {"$gte": since}}, sort=[("timestamp", 1)])

    def find_latest_by_sensor_id(self, sensor_id: str) -> dict | None:
        oid = self._to_object_id(sensor_id)
        if oid is None:
            return None
        doc = self.collection.find_one({"sensor_id": oid}, sort=[("timestamp", -1)])
        return self._to_entity(doc)

    def latest_by_sensor(self, sensor_ids: list) -> dict:
        """Return {sensor_id (str): latest reading} for the given sensor ObjectIds."""
        pipeline = [
            {"$match": {"sensor_id": {"$in": sensor_ids}}},
            {"$sort": {"timestamp": -1}},
            {"$group": {"_id": "$sensor_id", "doc": {"$first": "$$ROOT"}}},
        ]
        return {
            str(row["_id"]): self._to_entity(row["doc"])
            for row in self.collection.aggregate(pipeline)
        }
    
    def create_reading(self, sensor_id: str, values: list[dict], timestamp: datetime | None = None) -> dict:
        return self.create({
            "sensor_id": ObjectId(sensor_id),
            "timestamp": timestamp or datetime.now(timezone.utc),
            "values": values,
        })

    def move_readings(self, from_sensor_id: str, to_sensor_id: str) -> int:
        result = self.collection.update_many(
            {"sensor_id": ObjectId(from_sensor_id)},
            {"$set": {"sensor_id": ObjectId(to_sensor_id)}},
        )
        return result.modified_count


sensor_data = SensorDataRepository()