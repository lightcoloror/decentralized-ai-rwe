package rwe
import rego.v1

default decision := "DENY"

eligible if {
    input.synthetic == true
    input.identity_verified == true
    input.scope_supported == true
    input.materials == input.required_materials
    input.auto_enabled == true
}
decision := "ALLOW" if { eligible; input.condition_known == true }
decision := "PENDING" if { eligible; input.condition_known == false }
