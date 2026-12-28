"""RAGおよびVector Storeの抽象化と管理を担当するユースケースモジュール。

UI層とインフラ層の結合を疎にし、Vector StoreおよびStorageファイルの操作ロジックを提供します。
"""

from __future__ import annotations

import asyncio
from typing import Any

import structlog
from openai import NotFoundError
from openai.types.vector_store import VectorStore

from src.infrastructure.openai_client import OpenAIClient

log = structlog.get_logger()


class RAGUseCase:
    """Vector Store および Storage 上のファイルを操作・管理するユースケースクラス。"""

    def __init__(self, client: OpenAIClient) -> None:
        """RAGUseCase を初期化します。

        Args:
            client: OpenAI インフラストラクチャクライアント
        """
        self.client = client

    async def list_vector_stores(self) -> list[VectorStore]:
        """登録されている全 Vector Store の一覧を取得します。"""
        return await self.client.list_vector_stores()

    async def create_vector_store(self, name: str) -> VectorStore:
        """指定した名称で新規 Vector Store を作成します。"""
        return await self.client.create_vector_store(name=name)

    async def update_vector_store_name(self, store_id: str, new_name: str) -> None:
        """Vector Store の名称を更新します。"""
        await self.client.update_vector_store(store_id, new_name)

    async def delete_vector_store(self, store_id: str) -> bool:
        """Vector Store を削除します。"""
        return await self.client.delete_vector_store(vector_store_id=store_id)

    async def list_files_in_store(self, store_id: str) -> list[dict[str, Any]]:
        """指定された Vector Store 内の全ファイルのメタデータを並列取得します（物理ファイル欠損時もフォールバック行を返却）。"""
        vs_files = await self.client.list_files_in_store(vector_store_id=store_id)
        if not vs_files:
            return []

        sem = asyncio.Semaphore(8)

        async def _fetch_meta(vf: Any) -> dict[str, Any]:
            async with sem:
                try:
                    f = await self.client.retrieve_file(vf.id)
                    return {
                        "id": f.id,
                        "filename": f.filename,
                        "created_at": f.created_at,
                    }
                except Exception as e:
                    log.warning("ファイルのメタデータの取得に失敗しました", file_id=vf.id, error=str(e))
                    return {
                        "id": vf.id,
                        "filename": "(削除済みまたは取得不可のファイル)",
                        "created_at": int(getattr(vf, "created_at", 0) or 0),
                    }

        return list(await asyncio.gather(*(_fetch_meta(vf) for vf in vs_files)))

    async def upload_and_index_file(self, file_path: str, store_id: str) -> None:
        """ファイルをストレージにアップロードし、Vector Store へ関連付け（インデックス）します。"""
        f_obj = await self.client.upload_file(file_path=file_path)
        batch_created = False
        try:
            batch = await self.client.create_file_batch(vector_store_id=store_id, file_ids=[f_obj.id])
            batch_created = True
            status = await self.client.poll_batch_status(vector_store_id=store_id, batch_id=batch.id)
            if status != "completed":
                raise RuntimeError(f"Vector Store へのインデックス処理が失敗しました (status={status})")
        except BaseException:
            if batch_created:
                try:
                    await asyncio.shield(self.client.delete_file_from_store(vector_store_id=store_id, file_id=f_obj.id))
                except NotFoundError:
                    pass
                except Exception as unlink_err:
                    log.warning(
                        "Vector Store からのリンク解除クリーンアップに失敗しました",
                        store_id=store_id,
                        file_id=f_obj.id,
                        error=str(unlink_err),
                    )
            try:
                await asyncio.shield(self.client.delete_file(file_id=f_obj.id))
            except NotFoundError:
                pass
            except Exception as cleanup_err:
                log.warning(
                    "アップロード済みファイルのクリーンアップに失敗しました", file_id=f_obj.id, error=str(cleanup_err)
                )
            raise

    async def delete_file_from_store_and_storage(self, store_id: str, file_id: str) -> None:
        """Vector Store からファイルのリンクを解除し、物理ストレージからも削除します。"""
        try:
            await self.client.delete_file_from_store(vector_store_id=store_id, file_id=file_id)
        except NotFoundError:
            log.info(
                "Vector Store 上のファイルリンクは既に削除済みです",
                store_id=store_id,
                file_id=file_id,
            )
        try:
            await self.client.delete_file(file_id=file_id)
        except NotFoundError:
            log.info(
                "Storage 上の物理ファイルは既に削除済みです",
                file_id=file_id,
            )
