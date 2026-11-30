import unittest
from decimal import Decimal
from uuid import UUID

from notbank_python_sdk.client_connection import RequestType
from notbank_python_sdk.constants import WithdrawPaymentMethod
from notbank_python_sdk.core.endpoint_category import EndpointCategory
from notbank_python_sdk.core.response_handler import ResponseHandler
from notbank_python_sdk.error import ErrorCode, NotbankException
from notbank_python_sdk.notbank_client import NotbankClient
from notbank_python_sdk.requests_models import CreateFiatWithdrawRequest
from notbank_python_sdk.requests_models.confirm_fiat_withdraw_request import ConfirmFiatWithdrawRequest

from tests.stub_connection import FakeResponse, StubConnection


ENDPOINT = "wallet/fiat/withdrawal"
WITHDRAWAL_ID = "32347216-4a4c-49ee-b0a5-1ad993fe522b"
BANK_ACCOUNT_ID = UUID("5f0d3c1a-7b2e-4c9d-8a6f-1e2b3c4d5e6f")


def _request(payment_method=WithdrawPaymentMethod.BANK_TRANSFER, **kwargs):
    return CreateFiatWithdrawRequest(
        account_id=13,
        payment_method=payment_method,
        currency="ARS",
        amount=Decimal("1000"),
        **kwargs)


def _handle_error(payload, status_code=400):
    return ResponseHandler.handle_nb_response(
        FakeResponse(payload, status_code),
        lambda data: data,
        EndpointCategory.NB)


class CreateFiatWithdrawTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stub = StubConnection({"withdrawal_id": WITHDRAWAL_ID})
        cls.client = NotbankClient(cls.stub.as_client_connection())

    def test_uses_fiat_withdrawal_endpoint_nb_category_and_post(self):
        self.client.create_fiat_withdraw(_request(cbu="0118243162020008383701"))

        call = self.stub.last_call
        self.assertEqual(call.request_type, RequestType.POST)
        self.assertEqual(call.endpoint, ENDPOINT)
        self.assertIs(call.endpoint_category, EndpointCategory.NB)

    def test_sends_otp(self):
        self.client.create_fiat_withdraw(
            _request(cbu="0118243162020008383701", otp="123456"))

        self.assertEqual(self.stub.last_call.request_data["otp"], "123456")

    def test_omits_otp_when_none(self):
        self.client.create_fiat_withdraw(_request(cbu="0118243162020008383701"))

        self.assertNotIn("otp", self.stub.last_call.request_data)

    def test_sends_cvu_payment_method_and_otp(self):
        self.client.create_fiat_withdraw(_request(
            WithdrawPaymentMethod.CVU,
            bank_account_id=BANK_ACCOUNT_ID,
            otp="123456"))

        request_data = self.stub.last_call.request_data
        self.assertEqual(WithdrawPaymentMethod.CVU, 9)
        self.assertEqual(request_data["payment_method"], 9)
        self.assertEqual(request_data["otp"], "123456")
        self.assertEqual(request_data["bank_account_id"], str(BANK_ACCOUNT_ID))

    def test_sends_general_cvu_payment_method(self):
        self.client.create_fiat_withdraw(_request(
            WithdrawPaymentMethod.GENERAL_CVU,
            bank_account_id=BANK_ACCOUNT_ID))

        request_data = self.stub.last_call.request_data
        self.assertEqual(WithdrawPaymentMethod.GENERAL_CVU, 11)
        self.assertEqual(request_data["payment_method"], 11)
        self.assertNotIn("otp", request_data)

    def test_returns_withdrawal_id(self):
        result = self.client.create_fiat_withdraw(
            _request(cbu="0118243162020008383701", otp="123456"))

        self.assertIsInstance(result, str)
        self.assertEqual(result, WITHDRAWAL_ID)

    def test_returns_none_without_data(self):
        stub = StubConnection(None)
        client = NotbankClient(stub.as_client_connection())

        result = client.create_fiat_withdraw(
            _request(cbu="0118243162020008383701"))

        self.assertIsNone(result)

    def test_raises_required_token_server_code(self):
        with self.assertRaises(NotbankException) as context:
            _handle_error({
                "status": "error",
                "message": "2FA token is required",
                "code": "required_token"})

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.SERVER_ERROR)
        self.assertEqual(exception.server_code, "required_token")
        self.assertEqual(exception.http_status, 400)
        self.assertEqual(str(exception),
                         "(http code=400) 2FA token is required")

    def test_raises_required_token_on_pending_status(self):
        # Body and http status the server sends when the 2FA is missing.
        with self.assertRaises(NotbankException) as context:
            _handle_error({
                "status": "pending",
                "code": "required_token",
                "message": "Código de autenticación de dos pasos requerido"},
                401)

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.SERVER_ERROR)
        self.assertEqual(exception.server_code, "required_token")
        self.assertEqual(exception.http_status, 401)
        self.assertEqual(
            str(exception),
            "(http code=401) Código de autenticación de dos pasos requerido")

    def test_two_factor_not_activated_is_told_apart_by_http_status(self):
        # Body and http status the server sends when the user has no 2FA:
        # same server code as a missing 2FA, different http status.
        with self.assertRaises(NotbankException) as context:
            _handle_error({
                "status": "pending",
                "code": "required_token",
                "message": "Autenticación de dos pasos no activada"},
                400)

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.SERVER_ERROR)
        self.assertEqual(exception.server_code, "required_token")
        self.assertEqual(exception.http_status, 400)
        self.assertEqual(
            str(exception),
            "(http code=400) Autenticación de dos pasos no activada")

    def test_raises_server_error_on_unknown_status(self):
        with self.assertRaises(NotbankException) as context:
            _handle_error({"status": "rejected", "message": "rejected"}, 422)

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.SERVER_ERROR)
        self.assertEqual(exception.http_status, 422)
        self.assertEqual(str(exception), "(http code=422) rejected")

    def test_server_code_is_none_without_code(self):
        with self.assertRaises(NotbankException) as context:
            _handle_error({"status": "error", "message": "invalid amount"})

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.SERVER_ERROR)
        self.assertIsNone(exception.server_code)
        self.assertEqual(str(exception), "(http code=400) invalid amount")

    def test_numeric_server_code_is_text(self):
        with self.assertRaises(NotbankException) as context:
            _handle_error({"status": "error", "message": "failed", "code": 42})

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.SERVER_ERROR)
        self.assertEqual(exception.server_code, "42")
        self.assertEqual(str(exception), "(http code=400) failed")

    def test_notbank_exception_without_server_code(self):
        exception = NotbankException(ErrorCode.OPERATION_FAILED, "failed")

        self.assertIs(exception.code, ErrorCode.OPERATION_FAILED)
        self.assertIsNone(exception.server_code)
        self.assertIsNone(exception.http_status)
        self.assertEqual(str(exception), "failed")


class ConfirmFiatWithdrawTestCase(unittest.TestCase):
    def test_sends_attempt_code_to_withdrawal_endpoint(self):
        stub = StubConnection(None)
        client = NotbankClient(stub.as_client_connection())

        result = client.confirm_fiat_withdraw(ConfirmFiatWithdrawRequest(
            withdrawal_id=UUID(WITHDRAWAL_ID), attempt_code="123456"))

        self.assertIsNone(result)
        call = stub.last_call
        self.assertEqual(call.request_type, RequestType.POST)
        self.assertEqual(call.endpoint, ENDPOINT + "/" + WITHDRAWAL_ID)
        self.assertIs(call.endpoint_category, EndpointCategory.NB)
        self.assertEqual(call.request_data, {"attempt_code": "123456"})

    def test_raises_on_invalid_attempt_code(self):
        # The server answers a wrong code with status success and this data.
        stub = StubConnection(
            {"status_code": "invalid", "remaining_attempts": 2})
        client = NotbankClient(stub.as_client_connection())

        with self.assertRaises(NotbankException) as context:
            client.confirm_fiat_withdraw(ConfirmFiatWithdrawRequest(
                withdrawal_id=UUID(WITHDRAWAL_ID), attempt_code="000000"))

        exception = context.exception
        self.assertIs(exception.code, ErrorCode.OPERATION_FAILED)
        self.assertEqual(exception.server_code, "invalid")
        self.assertEqual(str(exception),
                         "invalid attempt code. remaining attempts: 2")


if __name__ == "__main__":
    unittest.main()
