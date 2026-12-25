package panel

import (
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"sort"
	"strconv"
	"strings"
	"time"
)

const (
	ignoreIP = "127.0.0.1"
)

type Client struct {
	BaseURL string
	APIKey  string
	http    *http.Client
}

func NewClient(baseURL, apiKey string) *Client {
	return &Client{
		BaseURL: strings.TrimRight(baseURL, "/"),
		APIKey:  apiKey,
		http:    &http.Client{Timeout: 15 * time.Second},
	}
}

type Node struct {
	ID   int    `json:"id"`
	Name string `json:"name"`
	FQDN string `json:"fqdn"`
}

type ServerInfo struct {
	Name         string `json:"name"`
	Identifier   string `json:"identifier"`
	Description  string `json:"description"`
	Suspended    bool   `json:"suspended"`
	Memory       int    `json:"memory"`
	CPU          int    `json:"cpu"`
	Disk         int    `json:"disk"`
	Image        string `json:"image"`
	Egg          string `json:"egg"`
	Owner        string `json:"owner"`
	Created      string `json:"created"`
	PrimaryAlloc int    `json:"-"`
}

type Allocation struct {
	Server  string
	Info    ServerInfo
	IP      string
	Port    int
	Proto   string
	Alias   string
	Primary bool
}

type listResponse struct {
	Data []struct {
		Attributes json.RawMessage `json:"attributes"`
	} `json:"data"`
	Meta struct {
		Pagination struct {
			TotalPages int `json:"total_pages"`
		} `json:"pagination"`
	} `json:"meta"`
}

func (c *Client) getAll(path string, params url.Values) ([]json.RawMessage, error) {
	var items []json.RawMessage
	page := 1
	for {
		q := url.Values{}
		for k, vs := range params {
			q[k] = vs
		}
		q.Set("per_page", "100")
		q.Set("page", strconv.Itoa(page))

		reqURL := fmt.Sprintf("%s/api/application/%s?%s", c.BaseURL, path, q.Encode())
		req, err := http.NewRequest(http.MethodGet, reqURL, nil)
		if err != nil {
			return nil, err
		}
		req.Header.Set("Accept", "application/json")
		req.Header.Set("Authorization", "Bearer "+c.APIKey)

		resp, err := c.http.Do(req)
		if err != nil {
			return nil, err
		}
		body, readErr := io.ReadAll(resp.Body)
		_ = resp.Body.Close()
		if readErr != nil {
			return nil, readErr
		}
		if resp.StatusCode < 200 || resp.StatusCode >= 300 {
			return nil, fmt.Errorf("panel API %s returned HTTP %d: %s", path, resp.StatusCode, strings.TrimSpace(string(body)))
		}

		var parsed listResponse
		if err := json.Unmarshal(body, &parsed); err != nil {
			return nil, err
		}
		for _, entry := range parsed.Data {
			items = append(items, entry.Attributes)
		}
		totalPages := parsed.Meta.Pagination.TotalPages
		if totalPages < 1 {
			totalPages = 1
		}
		if page >= totalPages {
			return items, nil
		}
		page++
	}
}

func (c *Client) FindCurrentNode(knownIPs map[string]bool) (*Node, error) {
	rawNodes, err := c.getAll("nodes", nil)
	if err != nil {
		return nil, err
	}
	var fqdns []string
	for _, raw := range rawNodes {
		var n Node
		if err := json.Unmarshal(raw, &n); err != nil {
			continue
		}
		fqdns = append(fqdns, n.FQDN)
		addrs, err := net.LookupHost(n.FQDN)
		if err != nil {
			continue
		}
		for _, addr := range addrs {
			if knownIPs[addr] {
				return &n, nil
			}
		}
	}
	return nil, fmt.Errorf("no Pterodactyl/Pelican node FQDN resolves to this machine (nodes: %v)", fqdns)
}

type serverAttrs struct {
	Identifier  string  `json:"identifier"`
	Name        string  `json:"name"`
	Description *string `json:"description"`
	Suspended   bool    `json:"suspended"`
	Allocation  int     `json:"allocation"`
	CreatedAt   string  `json:"created_at"`
	Limits      *struct {
		Memory int `json:"memory"`
		CPU    int `json:"cpu"`
		Disk   int `json:"disk"`
	} `json:"limits"`
	Container *struct {
		Image string `json:"image"`
	} `json:"container"`
	Relationships *struct {
		Allocations *struct {
			Data []struct {
				Attributes *struct {
					ID int `json:"id"`
				} `json:"attributes"`
			} `json:"data"`
		} `json:"allocations"`
		Egg *struct {
			Attributes *struct {
				Name string `json:"name"`
			} `json:"attributes"`
		} `json:"egg"`
		User *struct {
			Attributes *struct {
				Username string `json:"username"`
			} `json:"attributes"`
		} `json:"user"`
	} `json:"relationships"`
}

type allocAttrs struct {
	ID       int     `json:"id"`
	IP       string  `json:"ip"`
	Alias    *string `json:"alias"`
	IPAlias  *string `json:"ip_alias"`
	Port     int     `json:"port"`
	Assigned *bool   `json:"assigned"`
	ServerID *int    `json:"server_id"`
}

func (c *Client) LoadAllocations(nodeID int) ([]Allocation, error) {
	params := url.Values{}
	params.Set("include", "allocations,egg,user")
	rawServers, err := c.getAll("servers", params)
	if err != nil {
		return nil, err
	}

	owner := make(map[int]ServerInfo)
	for _, raw := range rawServers {
		var s serverAttrs
		if err := json.Unmarshal(raw, &s); err != nil {
			continue
		}
		info := ServerInfo{
			Name:         s.Name,
			Identifier:   s.Identifier,
			Suspended:    s.Suspended,
			PrimaryAlloc: s.Allocation,
		}
		if s.Description != nil {
			info.Description = *s.Description
		}
		if len(s.CreatedAt) >= 10 {
			info.Created = s.CreatedAt[:10]
		}
		if s.Limits != nil {
			info.Memory = s.Limits.Memory
			info.CPU = s.Limits.CPU
			info.Disk = s.Limits.Disk
		}
		if s.Container != nil {
			info.Image = s.Container.Image
		}
		if s.Relationships != nil {
			if s.Relationships.Egg != nil && s.Relationships.Egg.Attributes != nil {
				info.Egg = s.Relationships.Egg.Attributes.Name
			}
			if s.Relationships.User != nil && s.Relationships.User.Attributes != nil {
				info.Owner = s.Relationships.User.Attributes.Username
			}
			if s.Relationships.Allocations != nil {
				for _, a := range s.Relationships.Allocations.Data {
					if a.Attributes != nil {
						owner[a.Attributes.ID] = info
					}
				}
			}
		}
	}

	rawAllocs, err := c.getAll(fmt.Sprintf("nodes/%d/allocations", nodeID), nil)
	if err != nil {
		return nil, err
	}

	var rows []Allocation
	for _, raw := range rawAllocs {
		var a allocAttrs
		if err := json.Unmarshal(raw, &a); err != nil {
			continue
		}
		var alias string
		if a.Alias != nil && *a.Alias != "" {
			alias = *a.Alias
		} else if a.IPAlias != nil {
			alias = *a.IPAlias
		}

		var assigned bool
		if a.Assigned != nil {
			assigned = *a.Assigned
		} else {
			assigned = a.ServerID != nil
		}

		if !assigned || a.IP == ignoreIP || alias == "ignore" || alias == "local" {
			continue
		}

		info, ok := owner[a.ID]
		if !ok {
			info = ServerInfo{Name: "?"}
		}

		protos := []string{"TCP", "UDP"}
		if fields := strings.Fields(alias); len(fields) > 0 {
			first := strings.ToUpper(fields[0])
			if first == "TCP" || first == "UDP" {
				protos = []string{first}
			}
		}

		for _, proto := range protos {
			rows = append(rows, Allocation{
				Server:  info.Name,
				Info:    info,
				IP:      a.IP,
				Port:    a.Port,
				Proto:   proto,
				Alias:   alias,
				Primary: info.PrimaryAlloc == a.ID,
			})
		}
	}

	sort.Slice(rows, func(i, j int) bool {
		if rows[i].Port != rows[j].Port {
			return rows[i].Port < rows[j].Port
		}
		return rows[i].Proto < rows[j].Proto
	})

	return rows, nil
}
