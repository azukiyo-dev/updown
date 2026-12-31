"""Turn dollars into pairs of Up and Down, and back, through the relayer of Polymarket.

The relayer pays the gas. It only works with a wallet of the deposit kind (signature type 3).
The wallet signs one call to a public contract, and the relayer puts it on the chain.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import aiohttp

from updown.real.exchange import MILLION, Answer, clean

HOST = "https://relayer-v2.polymarket.com"
CHAIN = 137

# public contracts
PUSD = "0xC011a7E12a19f7B1f670d46F03B03f3342E82DFB"
FACTORY = "0x00000000000Fb5C9ADea0298D729A0CB3823Cc07"
ADAPTER = "0xAdA100Db00Ca00073811820692005400218FcE1f"
NEG_RISK_ADAPTER = "0xadA2005600Dec949baf300f4C6120000bDB6eAab"

DEADLINE = 600  # seconds during which the signed call can still be executed
POLL = 1.5  # seconds between two looks at the transaction
POLL_FOR = 25.0  # seconds before the answer is left unknown
DONE = ("STATE_MINED", "STATE_CONFIRMED")  # it is in a block
FAILED = ("STATE_FAILED", "STATE_INVALID")

NEEDED = (
    "Splitting and merging need the relayer keys of Polymarket: set UPDOWN_RELAYER_KEY and "
    "UPDOWN_RELAYER_ADDRESS, or type them when asked"
)

Request = Callable[..., Awaitable[tuple[int, object]]]


class NotSent(Exception):
    """The relayer was never reached, so it received nothing."""


@dataclass(frozen=True)
class RelayerKeys:
    key: str
    address: str

    def __repr__(self) -> str:
        return "RelayerKeys(hidden)"

    __str__ = __repr__

    @classmethod
    def read(cls, values: dict[str, str], ask: Callable[[str], str]) -> RelayerKeys:
        """From the environment, or typed without being shown."""
        key = values.get("UPDOWN_RELAYER_KEY") or ask("Relayer API key (hidden): ")
        address = values.get("UPDOWN_RELAYER_ADDRESS") or ask(
            "Address of the relayer API key (hidden): "
        )
        key, address = key.strip(), address.strip()
        if not key or not address:
            raise ValueError(NEEDED)
        if not re.fullmatch(r"[\x21-\x7e]{8,200}", key):
            raise ValueError("The relayer key does not look right")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", address):
            raise ValueError("The relayer address must be 0x and 40 hexadecimal characters")
        return cls(key, address)


def calldata(action: str, condition: str, amount: int) -> str:
    """The call to make. `amount` is in millionths of a dollar."""
    from eth_abi import encode
    from eth_utils import keccak

    name = {"split": "splitPosition", "merge": "mergePositions"}[action]
    market = bytes.fromhex(condition.removeprefix("0x"))
    if len(market) != 32 or amount <= 0:
        raise ValueError("Not a market or not an amount")
    selector = keccak(text=f"{name}(address,bytes32,bytes32,uint256[],uint256)")[:4]
    kinds = ["address", "bytes32", "bytes32", "uint256[]", "uint256"]
    return "0x" + (selector + encode(kinds, [PUSD, bytes(32), market, [1, 2], amount])).hex()


def sign(private: str, wallet: str, nonce: int, deadline: int, target: str, data: str) -> str:
    """The signature of the wallet on a batch of one call."""
    from eth_account import Account
    from eth_account.messages import encode_typed_data

    def fields(*pairs: str) -> list[dict]:
        return [dict(zip(("name", "type"), pair.split(":"))) for pair in pairs]

    message = {
        "primaryType": "Batch",
        "types": {
            "EIP712Domain": fields(
                "name:string", "version:string", "chainId:uint256", "verifyingContract:address"
            ),
            "Call": fields("target:address", "value:uint256", "data:bytes"),
            "Batch": fields("wallet:address", "nonce:uint256", "deadline:uint256", "calls:Call[]"),
        },
        "domain": {
            "name": "DepositWallet",
            "version": "1",
            "chainId": CHAIN,
            "verifyingContract": wallet,
        },
        "message": {
            "wallet": wallet,
            "nonce": nonce,
            "deadline": deadline,
            "calls": [{"target": target, "value": 0, "data": data}],
        },
    }
    signed = Account.sign_message(encode_typed_data(full_message=message), private)
    return "0x" + signed.signature.hex().removeprefix("0x")


class Relayer:
    """One transaction at a time: the next one needs the number that this one uses."""

    def __init__(
        self,
        private: str,
        wallet: str,
        keys: RelayerKeys,
        request: Request | None = None,
        clock: Callable[[], float] = time.time,
        pause: Callable[[float], Awaitable] = asyncio.sleep,
    ):
        self._private, self._wallet, self._keys = private, wallet, keys
        self._request = request or self._web
        self._clock, self._pause = clock, pause
        self._one = asyncio.Lock()
        self.hashes: dict[str, str] = {}  # of the transactions seen on the chain

    def __repr__(self) -> str:
        return "Relayer()"

    async def transfer(
        self,
        action: str,
        condition: str,
        pairs: float,
        neg_risk: bool = False,
        sending: Callable[[dict], None] | None = None,
    ) -> Answer:
        """Split or merge once. An unclear answer is never followed by a second sending.

        `sending` is told what must be remembered to look the transaction up later, first
        before it leaves."""
        async with self._one:
            answer = await self._transfer(action, condition, pairs, neg_risk, sending)
        answer.shares = pairs
        return answer

    async def _transfer(self, action, condition, pairs, neg_risk, sending) -> Answer:
        from eth_account import Account

        try:
            data = calldata(action, condition, round(pairs * MILLION))
            signer = Account.from_key(self._private).address
            status, found = await self._request(
                "GET", "/nonce", params={"address": signer, "type": "WALLET"}
            )
            if status != 200:
                raise ValueError(f"The relayer answered {status}: {found}")
            nonce, deadline = int(found["nonce"]), int(self._clock()) + DEADLINE
            target = NEG_RISK_ADAPTER if neg_risk else ADAPTER
            signature = sign(self._private, self._wallet, nonce, deadline, target, data)
        except Exception as problem:
            return Answer("refused", text=f"Nothing was sent. {clean(problem)}")
        body = {
            "type": "WALLET",
            "from": signer,
            "to": FACTORY,
            "nonce": str(nonce),
            "signature": signature,
            "metadata": f"updown {action}",
            "depositWalletParams": {
                "depositWallet": self._wallet,
                "deadline": str(deadline),
                "calls": [{"target": target, "value": "0", "data": data}],
            },
        }
        if sending:
            sending({"until": deadline})
        try:
            status, found = await self._request("POST", "/submit", body=json.dumps(body))
        except NotSent as problem:
            return Answer("refused", text=f"Nothing was sent. {clean(problem)}")
        except Exception as problem:
            return Answer("unknown", text=f"No answer from the relayer. {clean(problem)}")
        if status != 200:
            # A timeout or a conflict does not say that nothing was taken.
            state = "unknown" if status >= 500 or status in (408, 409) else "refused"
            return Answer(state, text=clean(f"The relayer answered {status}: {found}"))
        transaction = str(found.get("transactionID") or "") if isinstance(found, dict) else ""
        if not re.fullmatch(r"[0-9A-Za-z_\-]{1,80}", transaction):
            return Answer("unknown", text="The relayer gave no transaction number")
        if sending:
            sending({"id": transaction})
        return await self._follow(transaction)

    async def _follow(self, transaction: str) -> Answer:
        end = self._clock() + POLL_FOR
        while True:
            try:
                state = await self.state(transaction)
            except Exception:
                state = "waiting"
            if state == "done":
                tx_hash = self.hashes.get(transaction, "")
                return Answer("filled", 1.0, order=transaction, tx_hash=tx_hash)
            if state == "refused":
                return Answer("refused", order=transaction, text="The transaction failed")
            if self._clock() >= end:
                return Answer("unknown", order=transaction, text="Not confirmed yet")
            await self._pause(POLL)

    async def state(self, transaction: str) -> str:
        """`done`, `refused` or `waiting`. Raises when the relayer cannot be read."""
        status, found = await self._request("GET", "/transaction", params={"id": transaction})
        row = found[0] if isinstance(found, list) and found else found
        if status != 200 or not isinstance(row, dict):
            raise ValueError("The relayer does not answer about the transaction")
        tx_hash = str(row.get("transactionHash") or "")
        if re.fullmatch(r"0x[0-9a-fA-F]{64}", tx_hash):
            self.hashes[transaction] = tx_hash
        name = str(row.get("state") or "").upper()
        return "done" if name in DONE else "refused" if name in FAILED else "waiting"

    async def _web(self, method: str, path: str, params=None, body=None) -> tuple[int, object]:
        headers = {
            "RELAYER_API_KEY": self._keys.key,
            "RELAYER_API_KEY_ADDRESS": self._keys.address,
            "Content-Type": "application/json",
        }
        timeout = aiohttp.ClientTimeout(total=15)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                # A redirect would take the keys somewhere else.
                async with session.request(
                    method,
                    HOST + path,
                    params=params,
                    data=body,
                    headers=headers,
                    allow_redirects=False,
                ) as answer:
                    text = await answer.text()
        except aiohttp.ClientConnectorError:
            raise NotSent("The relayer cannot be reached") from None
        try:
            return answer.status, json.loads(text)
        except ValueError:
            return answer.status, text[:200]
