package upnp

import (
	"errors"
	"net"
	"sync"

	"github.com/huin/goupnp/dcps/internetgateway2"
)

type igdClient interface {
	AddPortMapping(NewRemoteHost string, NewExternalPort uint16, NewProtocol string, NewInternalPort uint16, NewInternalClient string, NewEnabled bool, NewPortMappingDescription string, NewLeaseDuration uint32) error
	DeletePortMapping(NewRemoteHost string, NewExternalPort uint16, NewProtocol string) error
	GetExternalIPAddress() (string, error)
	GetSpecificPortMappingEntry(NewRemoteHost string, NewExternalPort uint16, NewProtocol string) (uint16, string, bool, string, uint32, error)
}

type Client struct {
	mu         sync.Mutex
	igd        igdClient
	externalIP string
}

func LocalIP() (string, error) {
	conn, err := net.Dial("udp", "8.8.8.8:80")
	if err != nil {
		return "", err
	}
	defer conn.Close()
	addr, ok := conn.LocalAddr().(*net.UDPAddr)
	if !ok {
		return "", errors.New("could not determine local UDP address")
	}
	return addr.IP.String(), nil
}

func Discover() (*Client, error) {
	var igd igdClient

	if clients, _, err := internetgateway2.NewWANIPConnection2Clients(); err == nil && len(clients) > 0 {
		igd = clients[0]
	} else if clients, _, err := internetgateway2.NewWANIPConnection1Clients(); err == nil && len(clients) > 0 {
		igd = clients[0]
	} else if clients, _, err := internetgateway2.NewWANPPPConnection1Clients(); err == nil && len(clients) > 0 {
		igd = clients[0]
	}

	if igd == nil {
		return nil, errors.New("no UPnP gateway found on the network")
	}

	extIP, err := igd.GetExternalIPAddress()
	if err != nil {
		return nil, err
	}

	return &Client{igd: igd, externalIP: extIP}, nil
}

func (c *Client) ExternalIP() string {
	c.mu.Lock()
	defer c.mu.Unlock()
	if ip, err := c.igd.GetExternalIPAddress(); err == nil && ip != "" {
		c.externalIP = ip
	}
	return c.externalIP
}

func (c *Client) IsForwarded(port int, proto string) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	_, _, _, _, _, err := c.igd.GetSpecificPortMappingEntry("", uint16(port), proto)
	return err == nil
}

func (c *Client) Add(localIP string, port int, proto, desc string) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.igd.AddPortMapping("", uint16(port), proto, uint16(port), localIP, true, desc, 0)
}

func (c *Client) Delete(port int, proto string) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	if err := c.igd.DeletePortMapping("", uint16(port), proto); err != nil {
		// Already gone counts as success.
		if _, _, _, _, _, checkErr := c.igd.GetSpecificPortMappingEntry("", uint16(port), proto); checkErr != nil {
			return nil
		}
		return err
	}
	return nil
}
