package main

import (
	"crypto/tls"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"strings"
	"sync"
	"time"
)

type Route struct {
	Host    string
	Backend string
}

var clusterRoutes = []Route{
	{
		Host:    "github-emulator.ai-pipeline.svc.cluster.local",
		Backend: "https://github-emulator.ai-pipeline.svc.cluster.local:443",
	},
	{
		Host:    "jira-emulator.ai-pipeline.svc.cluster.local",
		Backend: "https://jira-emulator.ai-pipeline.svc.cluster.local:443",
	},
	{
		Host:    "dashboard.ai-pipeline.svc.cluster.local",
		Backend: "http://pipeline-dashboard.ai-pipeline.svc.cluster.local:5000",
	},
	{
		Host:    "fullsend-dashboard.ai-pipeline.svc.cluster.local",
		Backend: "http://fullsend-dashboard.ai-pipeline.svc.cluster.local:5000",
	},
	{
		Host:    "mlflow.ai-pipeline.svc.cluster.local",
		Backend: "http://mlflow.ai-pipeline.svc.cluster.local:5000",
	},
	{
		Host:    "markovd.ai-pipeline.svc.cluster.local",
		Backend: "http://markovd.ai-pipeline.svc.cluster.local:8080",
	},
	{
		Host:    "observatory.ai-pipeline.svc.cluster.local",
		Backend: "http://observatory.ai-pipeline.svc.cluster.local:8000",
	},
	{
		Host:    "gitlab-emulator.ai-pipeline.svc.cluster.local",
		Backend: "https://gitlab-emulator.ai-pipeline.svc.cluster.local:443",
	},
	{
		Host:    "org-pulse-frontend.ai-pipeline.svc.cluster.local",
		Backend: "http://org-pulse-frontend.ai-pipeline.svc.cluster.local:8080",
	},
	{
		Host:    "model-relay.ai-pipeline.svc.cluster.local",
		Backend: "http://model-relay.ai-pipeline.svc.cluster.local:8080",
	},
}

type ExternalService struct {
	Prefix  string
	Backend string
}

const slackBackend = "http://slack-emulator.ai-pipeline.svc.cluster.local:8080"

const occBackend = "http://openclaw-enterprise-api.openclaw-system.svc.cluster.local:8080"

var externalServices = []ExternalService{
	{Prefix: "occ.dashboard", Backend: occBackend},
	{Prefix: "slack.dashboard", Backend: slackBackend},
	{Prefix: "occ", Backend: occBackend},
	{Prefix: "slack", Backend: slackBackend},
	{Prefix: "github", Backend: "https://github-emulator.ai-pipeline.svc.cluster.local:443"},
	{Prefix: "jira", Backend: "https://jira-emulator.ai-pipeline.svc.cluster.local:443"},
	{Prefix: "dashboard", Backend: "http://pipeline-dashboard.ai-pipeline.svc.cluster.local:5000"},
	{Prefix: "fullsend", Backend: "http://fullsend-dashboard.ai-pipeline.svc.cluster.local:5000"},
	{Prefix: "mlflow", Backend: "http://mlflow.ai-pipeline.svc.cluster.local:5000"},
	{Prefix: "markovd", Backend: "http://markovd.ai-pipeline.svc.cluster.local:8080"},
	{Prefix: "observatory", Backend: "http://observatory.ai-pipeline.svc.cluster.local:8000"},
	{Prefix: "gitlab", Backend: "https://gitlab-emulator.ai-pipeline.svc.cluster.local:443"},
	{Prefix: "orgpulse", Backend: "http://org-pulse-frontend.ai-pipeline.svc.cluster.local:8080"},
	{Prefix: "relay-api", Backend: "http://model-relay.ai-pipeline.svc.cluster.local:8080"},
	{Prefix: "relay", Backend: "http://model-relay-admin.ai-pipeline.svc.cluster.local:8081"},
	{Prefix: "hooksink", Backend: "http://hooksink.ai-pipeline.svc.cluster.local:80"},
	{Prefix: "hooksink-admin", Backend: "http://hooksink-admin.ai-pipeline.svc.cluster.local:80"},
}

func getBreadboardDomain() string {
	domain := strings.TrimSpace(os.Getenv("BREADBOARD_DOMAIN"))
	if domain == "" {
		return "local"
	}
	return strings.TrimPrefix(domain, ".")
}

func buildRoutes(domain string) []Route {
	var r []Route
	r = append(r, clusterRoutes...)

	// Always register .local routes
	for _, svc := range externalServices {
		r = append(r, Route{
			Host:    svc.Prefix + ".local",
			Backend: svc.Backend,
		})
	}

	// If domain is configured and not "local", also register domain routes
	if domain != "" && domain != "local" {
		for _, svc := range externalServices {
			r = append(r, Route{
				Host:    svc.Prefix + "." + domain,
				Backend: svc.Backend,
			})
		}
	}

	return r
}

var (
	proxyCache      map[string]*httputil.ReverseProxy
	hostToBackend   map[string]string
	sharedTransport *http.Transport
	initOnce        sync.Once
)

func initProxies() {
	initProxiesForDomain(getBreadboardDomain())
}

func initProxiesForDomain(domain string) {
	if sharedTransport == nil {
		sharedTransport = &http.Transport{
			TLSClientConfig:       &tls.Config{InsecureSkipVerify: true},
			DialContext:           (&net.Dialer{Timeout: 5 * time.Second}).DialContext,
			ResponseHeaderTimeout: 120 * time.Second,
			MaxIdleConns:          100,
			MaxIdleConnsPerHost:   10,
			IdleConnTimeout:       90 * time.Second,
		}
	}

	proxyCache = make(map[string]*httputil.ReverseProxy)
	hostToBackend = make(map[string]string)

	routes := buildRoutes(domain)
	for _, route := range routes {
		host := strings.ToLower(route.Host)
		hostToBackend[host] = route.Backend

		if _, exists := proxyCache[route.Backend]; exists {
			continue
		}

		backendURL, err := url.Parse(route.Backend)
		if err != nil {
			log.Fatalf("Failed to parse backend URL %s: %v", route.Backend, err)
		}

		proxy := httputil.NewSingleHostReverseProxy(backendURL)
		proxy.Transport = transportForHost(host)
		proxy.ErrorHandler = func(w http.ResponseWriter, req *http.Request, err error) {
			log.Printf("proxy error: %s -> %s: %v", req.Header.Get("X-Forwarded-Host"), req.URL.Host, err)
			http.Error(w, "502 Bad Gateway", http.StatusBadGateway)
		}

		proxyCache[route.Backend] = proxy
	}

	log.Printf("Initialized %d cached reverse proxies for %d routes (domain=%s)", len(proxyCache), len(routes), domain)
}

func getBackend(host string) string {
	if idx := strings.Index(host, ":"); idx != -1 {
		host = host[:idx]
	}
	return hostToBackend[strings.ToLower(host)]
}

func inferenceHost(host string) bool {
	if idx := strings.Index(host, ":"); idx != -1 {
		host = host[:idx]
	}
	h := strings.ToLower(host)
	if h == "model-relay.ai-pipeline.svc.cluster.local" || strings.HasPrefix(h, "relay-api.") {
		return true
	}
	return false
}

func websocketUpgrade(r *http.Request) bool {
	return strings.EqualFold(r.Header.Get("Upgrade"), "websocket")
}

func transportForHost(host string) *http.Transport {
	if !inferenceHost(host) {
		return sharedTransport
	}
	transport := sharedTransport.Clone()
	// Nonstream inference can legitimately take minutes before its headers.
	// The relay/provider owns inference timeouts; client cancellation propagates.
	transport.ResponseHeaderTimeout = 0
	return transport
}

func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.WriteHeader(http.StatusOK)
	w.Write([]byte("ok"))
}

func proxyHandler(w http.ResponseWriter, r *http.Request) {
	backend := getBackend(r.Host)
	if backend == "" {
		log.Printf("No backend found for host: %s", r.Host)
		http.Error(w, "404 Not Found", http.StatusNotFound)
		return
	}

	proxy, ok := proxyCache[backend]
	if !ok {
		log.Printf("No cached proxy for backend: %s", backend)
		http.Error(w, "500 Internal Server Error", http.StatusInternalServerError)
		return
	}

	// OCC checks the public origin and does not trust forwarded client headers
	// for this pilot. Use Rewrite to strip all inbound forwarding headers.
	if backend == occBackend {
		target, _ := url.Parse(backend)
		occ := &httputil.ReverseProxy{
			Transport:    proxy.Transport,
			ErrorHandler: proxy.ErrorHandler,
			Rewrite: func(out *httputil.ProxyRequest) {
				out.SetURL(target)
				out.Out.Host = out.In.Host
			},
		}
		occ.ServeHTTP(w, r)
		return
	}

	if inferenceHost(r.Host) {
		// Server.WriteTimeout is an absolute response deadline, even for SSE
		// with heartbeats. Clear it for the dedicated inference virtual hosts.
		if err := http.NewResponseController(w).SetWriteDeadline(time.Time{}); err != nil {
			log.Printf("Cannot clear inference response deadline: %v", err)
			http.Error(w, "500 Internal Server Error", http.StatusInternalServerError)
			return
		}
	}

	if websocketUpgrade(r) {
		// The server's Read/WriteTimeouts stay on a hijacked connection and
		// would cut long-lived websocket sessions after 30s/120s.
		rc := http.NewResponseController(w)
		if err := rc.SetReadDeadline(time.Time{}); err != nil {
			log.Printf("Cannot clear websocket read deadline: %v", err)
		}
		if err := rc.SetWriteDeadline(time.Time{}); err != nil {
			log.Printf("Cannot clear websocket write deadline: %v", err)
		}
	}

	backendURL, _ := url.Parse(backend)

	originalDirector := proxy.Director
	director := func(req *http.Request) {
		originalDirector(req)
		req.Header.Set("X-Forwarded-Host", r.Host)
		req.Header.Set("X-Forwarded-Proto", "http")
		if r.TLS != nil {
			req.Header.Set("X-Forwarded-Proto", "https")
		}
		if backend != slackBackend {
			req.Host = backendURL.Hostname()
		}
	}

	wrapped := *proxy
	wrapped.Director = director

	// The backend sees its own service name as the Host (set above so its
	// certificate matches), and a framework that builds an absolute redirect
	// from the Host it saw, as Starlette does for a missing trailing slash,
	// answers with that name. The browser cannot resolve it. Point such a
	// Location back at the name the request came in on, with its scheme.
	scheme := "http"
	if r.TLS != nil {
		scheme = "https"
	}
	wrapped.ModifyResponse = func(resp *http.Response) error {
		location := resp.Header.Get("Location")
		if location == "" {
			return nil
		}
		target, err := url.Parse(location)
		if err != nil || target.Host == "" {
			return nil
		}
		if strings.EqualFold(target.Hostname(), backendURL.Hostname()) {
			target.Scheme = scheme
			target.Host = r.Host
			resp.Header.Set("Location", target.String())
		}
		return nil
	}

	log.Printf("%s %s -> %s%s", r.Method, r.Host, backend, r.URL.Path)

	wrapped.ServeHTTP(w, r)
}

func main() {
	initOnce.Do(initProxies)

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", healthHandler)
	mux.HandleFunc("/", proxyHandler)

	go func() {
		server := &http.Server{
			Addr:         ":80",
			Handler:      mux,
			ReadTimeout:  30 * time.Second,
			WriteTimeout: 120 * time.Second,
			IdleTimeout:  60 * time.Second,
		}
		log.Println("Starting HTTP server on :80")
		if err := server.ListenAndServe(); err != nil {
			log.Fatalf("HTTP server failed: %v", err)
		}
	}()

	certFile := os.Getenv("TLS_CERT_FILE")
	keyFile := os.Getenv("TLS_KEY_FILE")

	if certFile == "" {
		certFile = "/etc/tls/tls.crt"
	}
	if keyFile == "" {
		keyFile = "/etc/tls/tls.key"
	}

	tlsConfig := &tls.Config{
		MinVersion: tls.VersionTLS12,
	}

	// A split leaf lets clients with the previous constrained root continue to
	// validate every legacy hostname while updated clients use the new aliases.
	if sibling, err := tls.LoadX509KeyPair("/etc/tls-siblings/tls.crt", "/etc/tls-siblings/tls.key"); err == nil {
		domain := getBreadboardDomain()
		tlsConfig.GetCertificate = func(hello *tls.ClientHelloInfo) (*tls.Certificate, error) {
			switch strings.ToLower(hello.ServerName) {
			case "occ." + domain, "slack." + domain:
				return &sibling, nil
			default:
				return nil, nil
			}
		}
	} else if !os.IsNotExist(err) {
		log.Printf("Cannot load OCC/Slack certificate: %v", err)
	}

	if _, err := os.Stat(certFile); err == nil {
		log.Printf("Starting HTTPS server on :443 with cert: %s", certFile)
		server := &http.Server{
			Addr:         ":443",
			Handler:      mux,
			TLSConfig:    tlsConfig,
			ReadTimeout:  30 * time.Second,
			WriteTimeout: 120 * time.Second,
			IdleTimeout:  60 * time.Second,
		}

		if err := server.ListenAndServeTLS(certFile, keyFile); err != nil {
			log.Fatalf("HTTPS server failed: %v", err)
		}
	} else {
		log.Printf("TLS cert not found, running HTTP only")
		select {}
	}
}
