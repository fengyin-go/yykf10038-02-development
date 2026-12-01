"""内存数据仓库：给每个业务模块准备一份可筛选、可流转的示例数据。

真实项目里这里会换成数据库访问层；当前实现只依赖标准库，保证克隆下来就能起。
支持跨模块关联查询方法。
"""
from __future__ import annotations

from typing import Any

from app.seed import SEED_ROWS


class Store:
    def __init__(self) -> None:
        self._tables: dict[str, list[dict[str, Any]]] = {
            name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
        }

    def reset(self) -> None:
        """恢复到种子数据初始状态，供测试隔离使用。"""
        self._tables = {
            name: [dict(row) for row in rows] for name, rows in SEED_ROWS.items()
        }

    def module_names(self) -> list[str]:
        return sorted(self._tables)

    def rows(self, module: str) -> list[dict[str, Any]]:
        return self._tables.setdefault(module, [])

    def insert(self, module: str, row: dict[str, Any]) -> dict[str, Any]:
        """向指定表追加一条记录，并自动分配自增 id。"""
        rows = self.rows(module)
        new_row = dict(row)
        new_row["id"] = max((int(item.get("id", 0)) for item in rows), default=0) + 1
        rows.append(new_row)
        return new_row

    def find(self, module: str, entry_id: int) -> dict[str, Any] | None:
        for row in self.rows(module):
            if int(row.get("id", 0)) == entry_id:
                return row
        return None

    def find_by_field(self, module: str, field: str, value: Any) -> list[dict[str, Any]]:
        """按指定字段值查找模块内的记录列表。"""
        results: list[dict[str, Any]] = []
        for row in self.rows(module):
            if row.get(field) == value:
                results.append(row)
        return results

    def cross_linked(
        self,
        source_module: str,
        source_id: int,
        target_module: str,
        link_field: str,
    ) -> list[dict[str, Any]]:
        """跨模块联结查询：给定源模块的源记录ID，在目标模块中查找link_field匹配的记录。"""
        results: list[dict[str, Any]] = []
        for row in self.rows(target_module):
            if row.get(link_field) == source_id:
                results.append(row)
        return results

    def cross_aggregate(
        self,
        modules: list[str],
        status_field: str | None = None,
    ) -> dict[str, dict[str, int]]:
        """跨模块聚合统计：对多个模块按状态(或总计数)汇总。"""
        result: dict[str, dict[str, int]] = {}
        for mod in modules:
            rows = self.rows(mod)
            if status_field:
                by_status: dict[str, int] = {}
                for row in rows:
                    st = str(row.get(status_field, ""))
                    by_status[st] = by_status.get(st, 0) + 1
                result[mod] = by_status
            else:
                result[mod] = {"total": len(rows)}
        return result

    def overview(self) -> dict[str, object]:
        # 仅统计在服务注册表登记的业务模块，绕行台等辅助领域表不计入模块卡片
        from app.services import SERVICES

        names = [name for name in self.module_names() if name in SERVICES]
        modules: list[dict[str, object]] = []
        for name in names:
            rows = self.rows(name)
            modules.append({
                "name": name,
                "created": len(rows),
                "pending": sum(1 for row in rows if row.get("pending")),
                "abnormal": sum(1 for row in rows if row.get("abnormal")),
            })
        cards = [
            {"label": "业务模块", "value": len(modules)},
            {"label": "今日新增", "value": sum(int(item["created"]) for item in modules)},
            {"label": "待处理", "value": sum(int(item["pending"]) for item in modules)},
            {"label": "异常量", "value": sum(int(item["abnormal"]) for item in modules)},
        ]
        return {"cards": cards, "modules": modules}


store = Store()