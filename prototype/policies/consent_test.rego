package rwe_test
import rego.v1
import data.rwe.decision

base := {"synthetic":true,"identity_verified":true,"scope_supported":true,"condition_known":true,
         "materials":"SIMULATED_PUBLIC","required_materials":"SIMULATED_PUBLIC","auto_enabled":true}
test_allow if { decision == "ALLOW" with input as base }
test_disabled if { decision == "DENY" with input as object.union(base,{"auto_enabled":false}) }
test_unknown if { decision == "PENDING" with input as object.union(base,{"condition_known":false}) }
test_scope if { decision == "DENY" with input as object.union(base,{"scope_supported":false}) }
test_conflict if { decision == "DENY" with input as object.union(base,{"materials":"INTERNAL"}) }
test_no_identity if { decision == "DENY" with input as object.union(base,{"identity_verified":false}) }
test_empty if { decision == "DENY" with input as {} }
