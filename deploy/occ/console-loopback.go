// Loopback-only HTTPS for OCC console checks from the testbox host.
// This does not publish the console or change Breadboard ingress.
package main

import (
	"log"
	"net/http"
	"net/http/httputil"
	"net/netip"
	"net/url"
	"os"
	"time"
)

const host = "occ.testbox.local:18443"

func main() {
	if len(os.Args) != 4 {
		log.Fatal("usage: console-loopback TLS_CERT TLS_KEY OCC_CLUSTER_IP")
	}
	ip, err := netip.ParseAddr(os.Args[3])
	if err != nil || !ip.Is4() || !ip.IsPrivate() {
		log.Fatal("OCC_CLUSTER_IP must be a private IPv4 service address")
	}
	upstream := &url.URL{Scheme: "http", Host: netip.AddrPortFrom(ip, 8080).String()}
	proxy := &httputil.ReverseProxy{
		Rewrite: func(r *httputil.ProxyRequest) {
			r.SetURL(upstream)
			r.Out.Host = host
		},
	}
	server := &http.Server{
		Addr:              "127.0.0.1:18443",
		ReadHeaderTimeout: 10 * time.Second,
		Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.Host != host {
				http.Error(w, "unexpected console origin", http.StatusMisdirectedRequest)
				return
			}
			proxy.ServeHTTP(w, r)
		}),
	}
	log.Fatal(server.ListenAndServeTLS(os.Args[1], os.Args[2]))
}
