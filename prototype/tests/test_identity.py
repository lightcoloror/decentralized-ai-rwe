import sys
import time
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from joserfc import jwt
from joserfc.jwk import RSAKey,KeySet
from rwe.identity import validate_id_token,IdentityError,AuthStore

class IdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key=RSAKey.generate_key(2048,parameters={"kid":"synthetic-unit-test"})
        cls.keys=KeySet([cls.key])
    def signed(self,**changes):
        claims={"iss":"http://127.0.0.1:18801/realms/test","sub":"synthetic-sub","aud":"rwe-web","azp":"rwe-web",
                "exp":int(time.time())+300,"iat":int(time.time()),"nonce":"expected-nonce"}
        claims.update(changes)
        return jwt.encode({"alg":"RS256","kid":"synthetic-unit-test"},claims,self.key)
    def verify(self,token):return validate_id_token(token,self.keys,"http://127.0.0.1:18801/realms/test","expected-nonce")
    def test_real_signature_and_required_claims(self):
        self.assertEqual(self.verify(self.signed())["sub"],"synthetic-sub")
        for changes in [{"iss":"http://evil.invalid"},{"aud":"another-client"},{"azp":"another-client"},
                        {"nonce":"wrong"},{"exp":int(time.time())},{"sub":""}]:
            with self.subTest(changes=changes),self.assertRaises(IdentityError):self.verify(self.signed(**changes))
        with self.assertRaises(IdentityError):self.verify("forged.token.value")
    def test_login_state_bound_once_and_expires(self):
        runtime=ROOT/".runtime"/("SYN-identity-test-"+uuid.uuid4().hex);runtime.mkdir(parents=True)
        store=AuthStore(runtime)
        record={"state":"s","nonce":"n","verifier":"v","expires":time.time()+10}
        store.put_flow("cookie",record)
        with self.assertRaises(IdentityError):store.consume_flow("other","s")
        with self.assertRaises(IdentityError):store.consume_flow("cookie","wrong")
        # A bad callback consumes its own flow; no retry with an attacker-supplied state.
        with self.assertRaises(IdentityError):store.consume_flow("cookie","s")
        store.put_flow("cookie2",record)
        self.assertEqual(store.consume_flow("cookie2","s")["nonce"],"n")
        with self.assertRaises(IdentityError):store.consume_flow("cookie2","s")
        store.put_flow("expired",{**record,"expires":time.time()-1})
        with self.assertRaises(IdentityError):store.consume_flow("expired","s")

if __name__=="__main__":unittest.main()
