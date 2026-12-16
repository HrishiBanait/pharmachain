// Command pharmachain is the Hyperledger Fabric chaincode entry point. All business logic lives
// in the contract and rules packages; this package only adapts Fabric's stub and the caller's
// certificate to them.
package main

import (
	"log"

	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"
)

func main() {
	cc, err := contractapi.NewChaincode(&PharmaContract{})
	if err != nil {
		log.Panicf("creating PharmaChain chaincode: %v", err)
	}
	if err := cc.Start(); err != nil {
		log.Panicf("starting PharmaChain chaincode: %v", err)
	}
}
