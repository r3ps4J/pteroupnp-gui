package api

import (
	"crypto/hmac"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"sort"
	"sync"
	"time"

	"github.com/r3ps4j/pteroupnp-gui/internal/panel"
	"github.com/r3ps4j/pteroupnp-gui/internal/store"
	"github.com/r3ps4j/pteroupnp-gui/internal/upnp"
)

const (
	authCookieName = "pteroupnp_auth"
	allocCacheTTL  = 60 * time.Second
	liveCacheTTL   = 30 * time.Second
)

type Server struct {
	panel      *panel.Client
	store      *store.Store
	uiPassword string

	mu         sync.Mutex
	upnp       *upnp.Client
	localIP    string
	node       *panel.Node
	initErr    string
	restored   []string
	allocCache []panel.Allocation
	allocAt    time.Time
	liveCache  map[store.Key]bool
	liveAt     time.Time
}

func NewServer(p *panel.Client, s *store.Store, uiPassword string) *Server {
	return &Server{
		panel:      p,
		store:      s,
		uiPassword: uiPassword,
	}
}

func (s *Server) Init() error {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.initLocked()
}

func (s *Server) initLocked() error {
	localIP, err := upnp.LocalIP()
	if err != nil {
		s.initErr = err.Error()
		return err
	}
	u, err := upnp.Discover()
	if err != nil {
		s.initErr = err.Error()
		return err
	}
	extIP := u.ExternalIP()
	known := map[string]bool{localIP: true}
	if extIP != "" {
		known[extIP] = true
	}
	node, err := s.panel.FindCurrentNode(known)
	if err != nil {
		s.initErr = err.Error()
		return err
	}

	s.localIP = localIP
	s.upnp = u
	s.node = node
	s.initErr = ""

	restored := s.restoreLocked()
	if len(restored) > 0 {
		s.restored = append(s.restored, restored...)
		log.Printf("restored UPnP mappings: %v", restored)
	}
	return nil
}

func (s *Server) restoreLocked() []string {
	if s.upnp == nil {
		return nil
	}
	approved, err := s.store.List()
	if err != nil {
		log.Printf("failed to list stored mappings: %v", err)
		return nil
	}
	var restored []string
	for k, m := range approved {
		if !s.upnp.IsForwarded(k.Port, k.Proto) {
			desc := fmt.Sprintf("[ptero-upnp] %s %s", k.Proto, m.Label)
			if err := s.upnp.Add(s.localIP, k.Port, k.Proto, desc); err == nil {
				restored = append(restored, fmt.Sprintf("%s %d", k.Proto, k.Port))
			} else {
				log.Printf("failed to restore %s %d: %v", k.Proto, k.Port, err)
			}
		}
	}
	sort.Strings(restored)
	return restored
}

func (s *Server) Register(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/auth", s.handleAuth)
	mux.HandleFunc("POST /api/login", s.handleLogin)
	mux.HandleFunc("POST /api/logout", s.handleLogout)
	mux.HandleFunc("GET /api/state", s.requireAuth(s.handleState))
	mux.HandleFunc("GET /api/servers", s.requireAuth(s.handleServers))
	mux.HandleFunc("POST /api/forward", s.requireAuth(s.handleForward))
	mux.HandleFunc("POST /api/remove", s.requireAuth(s.handleRemove))
}

func (s *Server) expectedCookie() string {
	mac := hmac.New(sha256.New, []byte(s.uiPassword))
	_, _ = mac.Write([]byte("pteroupnp"))
	return hex.EncodeToString(mac.Sum(nil))
}

func (s *Server) isAuthed(r *http.Request) bool {
	if s.uiPassword == "" {
		return true
	}
	c, err := r.Cookie(authCookieName)
	if err != nil {
		return false
	}
	exp := s.expectedCookie()
	return subtle.ConstantTimeCompare([]byte(c.Value), []byte(exp)) == 1
}

func (s *Server) requireAuth(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if !s.isAuthed(r) {
			writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "unauthorized"})
			return
		}
		next(w, r)
	}
}

func (s *Server) handleAuth(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]bool{
		"required": s.uiPassword != "",
		"authed":   s.isAuthed(r),
	})
}

func (s *Server) handleLogin(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Password string `json:"password"`
	}
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid json"})
		return
	}
	if s.uiPassword != "" && subtle.ConstantTimeCompare([]byte(body.Password), []byte(s.uiPassword)) != 1 {
		writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "wrong password"})
		return
	}
	http.SetCookie(w, &http.Cookie{
		Name:     authCookieName,
		Value:    s.expectedCookie(),
		Path:     "/",
		HttpOnly: true,
		SameSite: http.SameSiteStrictMode,
	})
	writeJSON(w, http.StatusOK, map[string]bool{"ok": true})
}

func (s *Server) handleLogout(w http.ResponseWriter, r *http.Request) {
	http.SetCookie(w, &http.Cookie{
		Name:     authCookieName,
		Value:    "",
		Path:     "/",
		MaxAge:   -1,
		HttpOnly: true,
		SameSite: http.SameSiteStrictMode,
	})
	writeJSON(w, http.StatusOK, map[string]bool{"ok": true})
}

type nodeDTO struct {
	Name string `json:"name"`
	FQDN string `json:"fqdn"`
}

type stateResp struct {
	Node       *nodeDTO `json:"node"`
	LocalIP    string   `json:"localIp"`
	ExternalIP string   `json:"externalIp"`
	Error      string   `json:"error,omitempty"`
	Restored   []string `json:"restored"`
}

func (s *Server) handleState(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.upnp == nil || s.node == nil || r.URL.Query().Get("retry") == "1" {
		_ = s.initLocked()
	}

	resp := stateResp{
		LocalIP:  s.localIP,
		Error:    s.initErr,
		Restored: s.restored,
	}
	if resp.Restored == nil {
		resp.Restored = []string{}
	}
	s.restored = nil

	if s.node != nil {
		resp.Node = &nodeDTO{Name: s.node.Name, FQDN: s.node.FQDN}
	}
	if s.upnp != nil {
		resp.ExternalIP = s.upnp.ExternalIP()
	}
	writeJSON(w, http.StatusOK, resp)
}

type portDTO struct {
	Port    int     `json:"port"`
	Proto   string  `json:"proto"`
	IP      string  `json:"ip"`
	Primary bool    `json:"primary"`
	Status  string  `json:"status"`
	Since   *string `json:"since"`
}

type serverDTO struct {
	Name        string    `json:"name"`
	Identifier  string    `json:"identifier"`
	Description string    `json:"description"`
	Suspended   bool      `json:"suspended"`
	Memory      int       `json:"memory"`
	CPU         int       `json:"cpu"`
	Disk        int       `json:"disk"`
	Image       string    `json:"image"`
	Egg         string    `json:"egg"`
	Owner       string    `json:"owner"`
	Created     string    `json:"created"`
	Ports       []portDTO `json:"ports"`
}

type staleDTO struct {
	Port  int    `json:"port"`
	Proto string `json:"proto"`
	Label string `json:"label"`
	Since string `json:"since"`
}

func (s *Server) allocationsLocked() ([]panel.Allocation, error) {
	if s.node == nil {
		return nil, errors.New(s.initErr)
	}
	if s.allocCache == nil || time.Since(s.allocAt) > allocCacheTTL {
		allocs, err := s.panel.LoadAllocations(s.node.ID)
		if err != nil {
			return nil, err
		}
		s.allocCache = allocs
		s.allocAt = time.Now()
	}
	return s.allocCache, nil
}

func (s *Server) handleServers(w http.ResponseWriter, r *http.Request) {
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.upnp == nil || s.node == nil {
		if err := s.initLocked(); err != nil {
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": err.Error()})
			return
		}
	}

	var restoredNow []string
	if r.URL.Query().Get("refresh") == "1" {
		s.allocAt = time.Time{}
		s.liveAt = time.Time{}
		restoredNow = s.restoreLocked()
	}

	allocs, err := s.allocationsLocked()
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": err.Error()})
		return
	}

	approved, err := s.store.List()
	if err != nil {
		writeJSON(w, http.StatusInternalServerError, map[string]string{"error": err.Error()})
		return
	}

	if s.liveCache == nil || time.Since(s.liveAt) > liveCacheTTL {
		live := make(map[store.Key]bool, len(allocs))
		for _, a := range allocs {
			k := store.Key{Port: a.Port, Proto: a.Proto}
			live[k] = s.upnp.IsForwarded(a.Port, a.Proto)
		}
		s.liveCache = live
		s.liveAt = time.Now()
	}

	byServer := make(map[string]*serverDTO)
	listed := make(map[store.Key]bool, len(allocs))

	for _, a := range allocs {
		k := store.Key{Port: a.Port, Proto: a.Proto}
		listed[k] = true

		srv, ok := byServer[a.Server]
		if !ok {
			srv = &serverDTO{
				Name:        a.Server,
				Identifier:  a.Info.Identifier,
				Description: a.Info.Description,
				Suspended:   a.Info.Suspended,
				Memory:      a.Info.Memory,
				CPU:         a.Info.CPU,
				Disk:        a.Info.Disk,
				Image:       a.Info.Image,
				Egg:         a.Info.Egg,
				Owner:       a.Info.Owner,
				Created:     a.Info.Created,
				Ports:       []portDTO{},
			}
			byServer[a.Server] = srv
		}

		status := "pending"
		if s.liveCache[k] {
			status = "forwarded"
		} else if _, isApp := approved[k]; isApp {
			status = "missing"
		}

		var since *string
		if m, isApp := approved[k]; isApp && m.CreatedAt != "" {
			ts := store.FormatRFC3339(m.CreatedAt)
			since = &ts
		}

		srv.Ports = append(srv.Ports, portDTO{
			Port:    a.Port,
			Proto:   a.Proto,
			IP:      a.IP,
			Primary: a.Primary,
			Status:  status,
			Since:   since,
		})
	}

	servers := make([]serverDTO, 0, len(byServer))
	for _, srv := range byServer {
		sort.Slice(srv.Ports, func(i, j int) bool {
			if srv.Ports[i].Port != srv.Ports[j].Port {
				return srv.Ports[i].Port < srv.Ports[j].Port
			}
			return srv.Ports[i].Proto < srv.Ports[j].Proto
		})
		servers = append(servers, *srv)
	}
	sort.Slice(servers, func(i, j int) bool {
		return servers[i].Name < servers[j].Name
	})

	stale := make([]staleDTO, 0)
	for k, m := range approved {
		if !listed[k] {
			stale = append(stale, staleDTO{
				Port:  k.Port,
				Proto: k.Proto,
				Label: m.Label,
				Since: store.FormatRFC3339(m.CreatedAt),
			})
		}
	}
	sort.Slice(stale, func(i, j int) bool {
		if stale[i].Port != stale[j].Port {
			return stale[i].Port < stale[j].Port
		}
		return stale[i].Proto < stale[j].Proto
	})

	if restoredNow == nil {
		restoredNow = []string{}
	}

	writeJSON(w, http.StatusOK, map[string]any{
		"servers":  servers,
		"stale":    stale,
		"restored": restoredNow,
	})
}

type portReq struct {
	Ports []store.Key `json:"ports"`
}

func (s *Server) handleForward(w http.ResponseWriter, r *http.Request) {
	var req portReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid json"})
		return
	}

	s.mu.Lock()
	defer s.mu.Unlock()

	if s.upnp == nil || s.node == nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "UPnP gateway not ready"})
		return
	}

	allocs, err := s.allocationsLocked()
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": err.Error()})
		return
	}

	byKey := make(map[store.Key]panel.Allocation, len(allocs))
	for _, a := range allocs {
		byKey[store.Key{Port: a.Port, Proto: a.Proto}] = a
	}

	okCount, failCount := 0, 0
	for _, p := range req.Ports {
		a, exists := byKey[p]
		if !exists {
			failCount++
			continue
		}
		if s.upnp.IsForwarded(p.Port, p.Proto) {
			continue
		}
		label := fmt.Sprintf("%s:%d (%s)", a.IP, p.Port, a.Server)
		desc := fmt.Sprintf("[ptero-upnp] %s %s", p.Proto, label)
		if err := s.upnp.Add(s.localIP, p.Port, p.Proto, desc); err != nil {
			log.Printf("forward %s %d failed: %v", p.Proto, p.Port, err)
			failCount++
			continue
		}
		if err := s.store.Add(p.Port, p.Proto, label); err != nil {
			log.Printf("store add %s %d failed: %v", p.Proto, p.Port, err)
		}
		okCount++
	}

	s.liveAt = time.Time{}
	writeJSON(w, http.StatusOK, map[string]int{"ok": okCount, "failed": failCount})
}

func (s *Server) handleRemove(w http.ResponseWriter, r *http.Request) {
	var req portReq
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid json"})
		return
	}

	s.mu.Lock()
	defer s.mu.Unlock()

	if s.upnp == nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "UPnP gateway not ready"})
		return
	}

	okCount, failCount := 0, 0
	for _, p := range req.Ports {
		if err := s.upnp.Delete(p.Port, p.Proto); err != nil {
			log.Printf("remove %s %d failed: %v", p.Proto, p.Port, err)
			failCount++
			continue
		}
		if err := s.store.Delete(p.Port, p.Proto); err != nil {
			log.Printf("store delete %s %d failed: %v", p.Proto, p.Port, err)
		}
		okCount++
	}

	s.liveAt = time.Time{}
	writeJSON(w, http.StatusOK, map[string]int{"ok": okCount, "failed": failCount})
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}
