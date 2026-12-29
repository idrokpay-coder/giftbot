"""Platformaning TON hamyoni: MarketApp qaytargan tranzaksiyani imzolab yuboradi."""
import time

from ..config import get_settings
from ..errors import AppError


async def send(tx: dict) -> str:
    """Tranzaksiyani yuborib, xabar xeshini qaytaradi. Faqat bitta worker chaqiradi."""
    from ton_core import Address, Cell, NetworkGlobalID, StateInit
    from tonutils.clients import ToncenterClient
    from tonutils.contracts.wallet import TONTransferBuilder, WalletV3R2, WalletV4R2, WalletV5R1

    s = get_settings()
    if tx.get("validUntil") and int(tx["validUntil"]) < time.time() + 10:
        raise AppError("Tranzaksiya muddati o'tgan")
    client = ToncenterClient(NetworkGlobalID.MAINNET, api_key=s.toncenter_api_key or None)
    await client.connect()
    try:
        cls = {"v3r2": WalletV3R2, "v4r2": WalletV4R2, "v5r1": WalletV5R1}[s.ton_wallet_version]
        wallet, *_ = cls.from_mnemonic(client, s.ton_mnemonic)
        if wallet.address != Address(s.ton_wallet_address):
            raise AppError("TON_MNEMONIC va TON_WALLET_ADDRESS mos emas (TON_WALLET_VERSION ni tekshiring)")
        messages = [TONTransferBuilder(
            destination=m["address"], amount=int(m["amount"]),
            body=Cell.one_from_boc(m["payload"]) if m.get("payload") else None,
            state_init=StateInit.deserialize(Cell.one_from_boc(m["stateInit"]).begin_parse()) if m.get("stateInit") else None,
        ) for m in tx["messages"]]
        return (await wallet.batch_transfer_message(messages)).normalized_hash
    finally:
        await client.close()
