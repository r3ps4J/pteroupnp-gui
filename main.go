package main

import (
	"embed"
	"io/fs"
	"log"
	"net/http"
	"os"
	"strings"

	"github.com/r3ps4j/pteroupnp-gui/internal/api"
	"github.com/r3ps4j/pteroupnp-gui/internal/panel"
	"github.com/r3ps4j/pteroupnp-gui/internal/store"
)

//go:embed all:frontend/build
var frontendFS embed.FS

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func main() {
	panelURL := envOr("PANEL_URL", "http://localhost")
	apiKey := os.Getenv("API_KEY")
	uiPassword := os.Getenv("UI_PASSWORD")
	dbPath := envOr("DB_PATH", "data/pteroupnp.db")
	port := envOr("PORT", "8180")

	st, err := store.Open(dbPath)
	if err != nil {
		log.Fatalf("failed to open database %q: %v", dbPath, err)
	}
	defer st.Close()

	srv := api.NewServer(panel.NewClient(panelURL, apiKey), st, uiPassword)
	if err := srv.Init(); err != nil {
		log.Printf("startup warning (will retry on request): %v", err)
	}

	mux := http.NewServeMux()
	srv.Register(mux)

	buildFS, err := fs.Sub(frontendFS, "frontend/build")
	if err != nil {
		log.Fatalf("failed to mount embedded frontend: %v", err)
	}
	fileServer := http.FileServer(http.FS(buildFS))

	mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
		if strings.HasPrefix(r.URL.Path, "/api/") {
			http.NotFound(w, r)
			return
		}
		clean := strings.TrimPrefix(r.URL.Path, "/")
		if clean != "" {
			if _, err := fs.Stat(buildFS, clean); err != nil {
				r.URL.Path = "/"
			}
		}
		fileServer.ServeHTTP(w, r)
	})

	addr := ":" + port
	log.Printf("PteroUPnP listening on http://0.0.0.0%s", addr)
	log.Fatal(http.ListenAndServe(addr, mux))
}
