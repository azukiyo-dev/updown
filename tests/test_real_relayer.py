"""Split and merge through the relayer, with a fake one. All the keys here are invented."""

import asyncio
import json

import pytest

from updown.real import relayer
from updown.real.relayer import NotSent, Relayer, RelayerKeys

pytest.importorskip("eth_account")

PRIVATE = "0x" + "4c" * 32
WALLET = "0x" + "1" * 40
CONDITION = "0x" + "ab" * 32
KEY = "0d9f1c52-aaaa-bbbb-cccc-7b7e3f0a9d11"
KEYS = RelayerKeys(KEY, "0xdb00079cad3e665853bf766efe26f4c38cdbdcda")
NOW = 1_800_000_000

# Computed apart, by hand: ABI words, EIP-712 hashes and the ECDSA signature.
SPLIT = (
    "0x72ce4275"
    "000000000000000000000000c011a7e12a19f7b1f670d46f03b03f3342e82dfb"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "abababababababababababababababababababababababababababababababab"
    "00000000000000000000000000000000000000000000000000000000000000a0"
    "0000000000000000000000000000000000000000000000000000000000bc4b20"
    "0000000000000000000000000000000000000000000000000000000000000002"
    "0000000000000000000000000000000000000000000000000000000000000001"
    "0000000000000000000000000000000000000000000000000000000000000002"
)
SIGNED = {
    ("split", False): (
        "0xAdA100Db00Ca00073811820692005400218FcE1f",
        SPLIT,
        "0x81971af5d35b059beeadbb9088dc62ce52dbd624741992cc8b7fc7d26032b72c"
        "2de882d2d4307c47daa93386941a18e5399f89bb1795132605086a006151d3271c",
    ),
    ("merge", False): (
        "0xAdA100Db00Ca00073811820692005400218FcE1f",
        "0x9e7212ad" + SPLIT[10:],
        "0x2ecf7f4edcf169aea3dcc9e47615e55f8445abeebf66445c7648ab79415d778d"
        "298af59d61b1f6c6154fd31aa818dc7884561cd7c3ef16e41b6e73453037df2c1c",
    ),
    ("split", True): (
        "0xadA2005600Dec949baf300f4C6120000bDB6eAab",
        SPLIT,
        "0x47b6739cf480b7c5a3f2c2886b4faaa16c1aac3d2056dfb14716cf18862968d0"
        "52503e9668a0ba9a19fdc7ed8633d7445369cd938409e874298a038c77f8fd0b1c",
    ),
}


class Fake:
    """Answers like the relayer. `submit` and `states` say how it behaves."""

    def __init__(self):
        self.now = NOW
        self.sent = []
        self.asked = []
        self.nonce = (200, {"nonce": "7"})
        self.submit = (200, {"transactionID": "tx-1", "state": "STATE_NEW"})
        self.states = ["STATE_MINED"]

    async def request(self, method, path, params=None, body=None):
        self.asked.append((method, path, params))
        if path == "/nonce":
            return _give(self.nonce)
        if path == "/submit":
            self.sent.append(json.loads(body))
            return _give(self.submit)
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(state, Exception):
            raise state
        return 200, [{"state": state, "transactionHash": "0x" + "cd" * 32}]

    async def pause(self, seconds):
        self.now += seconds


def _give(answer):
    if isinstance(answer, Exception):
        raise answer
    return answer


def make(fake):
    return Relayer(PRIVATE, WALLET, KEYS, fake.request, lambda: fake.now, fake.pause)


def transfer(fake, action="split", pairs=12.34, neg_risk=False, sending=None):
    return asyncio.run(make(fake).transfer(action, CONDITION, pairs, neg_risk, sending))


@pytest.mark.parametrize("action, neg_risk", SIGNED)
def test_the_signed_data_is_exactly_the_expected_one(action, neg_risk):
    fake = Fake()
    assert transfer(fake, action, neg_risk=neg_risk).state == "filled"
    (body,) = fake.sent
    target, data, signature = SIGNED[action, neg_risk]
    assert body == {
        "type": "WALLET",
        "from": "0xdB00079cad3e665853Bf766eFe26F4C38cdbdCDA",
        "to": "0x00000000000Fb5C9ADea0298D729A0CB3823Cc07",
        "nonce": "7",
        "signature": signature,
        "metadata": f"updown {action}",
        "depositWalletParams": {
            "depositWallet": WALLET,
            "deadline": str(NOW + 600),
            "calls": [{"target": target, "value": "0", "data": data}],
        },
    }
    assert fake.asked[0] == (
        "GET",
        "/nonce",
        {"address": "0xdB00079cad3e665853Bf766eFe26F4C38cdbdCDA", "type": "WALLET"},
    )


def test_done_only_once_it_is_in_a_block():
    fake, told = Fake(), []
    fake.states = ["STATE_NEW", "STATE_EXECUTED", "STATE_CONFIRMED"]
    answer = transfer(fake, sending=told.append)
    assert (answer.state, answer.order, answer.shares) == ("filled", "tx-1", 12.34)
    assert answer.tx_hash == "0x" + "cd" * 32
    assert fake.now == NOW + 2 * relayer.POLL
    assert told == [{"until": NOW + 600}, {"id": "tx-1"}]


@pytest.mark.parametrize("state", ["STATE_FAILED", "STATE_INVALID"])
def test_a_transaction_that_fails_is_refused(state):
    fake = Fake()
    fake.states = [state]
    answer = transfer(fake)
    assert (answer.state, answer.order) == ("refused", "tx-1")


@pytest.mark.parametrize(
    "submit, state",
    [
        ((400, {"error": "bad signature"}), "refused"),
        ((401, "unauthorized"), "refused"),
        ((429, "too many requests"), "refused"),
        ((408, "request timeout"), "unknown"),
        ((409, "conflict"), "unknown"),
        ((500, "oops"), "unknown"),
        ((200, {"state": "STATE_NEW"}), "unknown"),
        ((200, "what"), "unknown"),
        (asyncio.TimeoutError(), "unknown"),
        (OSError("reset by peer"), "unknown"),
        (NotSent("cannot connect"), "refused"),
    ],
)
def test_what_an_answer_to_the_sending_means(submit, state):
    fake = Fake()
    fake.submit = submit
    assert transfer(fake).state == state
    assert len(fake.sent) == 1  # never sent twice


@pytest.mark.parametrize("nonce", [(500, "oops"), (200, {}), OSError("no network")])
def test_without_a_nonce_nothing_is_sent(nonce):
    fake, told = Fake(), []
    fake.nonce = nonce
    assert transfer(fake, sending=told.append).state == "refused"
    assert fake.sent == [] and told == []


def test_no_confirmation_in_time_is_unknown():
    fake = Fake()
    fake.states = ["STATE_NEW", OSError("no network"), "STATE_EXECUTED"]
    answer = transfer(fake)
    assert (answer.state, answer.order) == ("unknown", "tx-1")
    assert fake.now >= NOW + relayer.POLL_FOR
    assert len(fake.sent) == 1


@pytest.mark.parametrize("pairs", [0, -1, 0.0000001])
def test_a_strange_amount_is_never_signed(pairs):
    fake = Fake()
    assert transfer(fake, pairs=pairs).state == "refused"
    assert fake.sent == []


def test_a_condition_that_is_not_one_is_never_signed():
    fake = Fake()
    answer = asyncio.run(make(fake).transfer("split", "0xabcd", 1, False))
    assert answer.state == "refused" and fake.sent == []


def test_the_keys_of_the_relayer_never_appear():
    fake = Fake()
    for text in (repr(KEYS), str(KEYS), f"{KEYS}", repr([KEYS]), repr(make(fake))):
        assert KEY[:8] not in text and "db00079c" not in text and "4c4c" not in text


@pytest.mark.parametrize(
    "problem",
    [
        OSError(f"header RELAYER_API_KEY: {KEY}"),
        OSError(f"GET /nonce?address={KEYS.address} with {PRIVATE} for {WALLET}"),
    ],
)
def test_an_error_never_shows_a_key_or_an_address(problem):
    for place in ("nonce", "submit"):
        fake = Fake()
        setattr(fake, place, problem)
        text = transfer(fake).text
        for secret in (KEY, KEYS.address[2:], PRIVATE[2:], WALLET[2:]):
            assert secret not in text


def test_an_answer_of_the_relayer_is_cleaned_too():
    fake = Fake()
    fake.submit = (400, {"error": f"signature {SIGNED['split', False][2]} of {WALLET}"})
    text = transfer(fake).text
    assert "81971af5" not in text and "1111" not in text


def test_the_keys_come_from_the_environment_or_are_asked():
    values = {"UPDOWN_RELAYER_KEY": KEY, "UPDOWN_RELAYER_ADDRESS": KEYS.address}
    assert RelayerKeys.read(values, None) == KEYS
    asked = iter([f" {KEY} ", KEYS.address])
    assert RelayerKeys.read({}, lambda text: next(asked)) == KEYS


@pytest.mark.parametrize(
    "typed", [("", ""), (KEY, ""), ("", KEYS.address), (KEY, "0x12"), ("a b c d e f g h", WALLET)]
)
def test_missing_or_wrong_relayer_keys_are_refused_without_showing_them(typed):
    asked = iter(typed)
    with pytest.raises(ValueError) as problem:
        RelayerKeys.read({}, lambda text: next(asked))
    assert KEY not in str(problem.value) and "0x12" not in str(problem.value)
