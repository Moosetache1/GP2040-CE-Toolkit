package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"time"
)

var releasesURL = "https://api.github.com/repos/OpenStickCommunity/GP2040-CE/releases?per_page=40"

type Asset struct {
	Name   string `json:"name"`
	URL    string `json:"browser_download_url"`
	Size   int64  `json:"size"`
	Digest string `json:"digest"`
}
type Release struct {
	Tag        string  `json:"tag_name"`
	Body       string  `json:"body"`
	Published  string  `json:"published_at"`
	Prerelease bool    `json:"prerelease"`
	Draft      bool    `json:"draft"`
	Page       string  `json:"html_url"`
	Assets     []Asset `json:"assets"`
}

type version struct {
	n     [3]int
	pre   string // "" for a final release
	extra int    // commits after the tag, from git describe
	ok    bool
}

var verRe = regexp.MustCompile(`^v?(\d+)\.(\d+)\.(\d+)(?:-(.+))?$`)
var descRe = regexp.MustCompile(`^(?:(.*)-)?(\d+)-g[0-9a-f]+(?:-dirty)?$`)

func parseVersion(s string) (v version) {
	m := verRe.FindStringSubmatch(strings.TrimSpace(s))
	if m == nil {
		return
	}
	for i := range v.n {
		v.n[i], _ = strconv.Atoi(m[i+1])
	}
	v.pre = strings.ToLower(strings.TrimSuffix(m[4], "-dirty"))
	if v.pre == "dirty" {
		v.pre = ""
	}
	if d := descRe.FindStringSubmatch(v.pre); d != nil {
		v.pre = d[1]
		v.extra, _ = strconv.Atoi(d[2])
	}
	v.ok = true
	return
}

var numRe = regexp.MustCompile(`\d+|\D+`)

func cmpPre(a, b string) int {
	x, y := numRe.FindAllString(a, -1), numRe.FindAllString(b, -1)
	for i := 0; i < len(x) && i < len(y); i++ {
		p, e1 := strconv.Atoi(x[i])
		q, e2 := strconv.Atoi(y[i])
		if e1 == nil && e2 == nil {
			if p != q {
				return p - q
			}
		} else if c := strings.Compare(x[i], y[i]); c != 0 {
			return c
		}
	}
	return len(x) - len(y)
}

func (a version) cmp(b version) int {
	for i := range a.n {
		if a.n[i] != b.n[i] {
			return a.n[i] - b.n[i]
		}
	}
	if a.pre != b.pre {
		if a.pre == "" {
			return 1
		}
		if b.pre == "" {
			return -1
		}
		return cmpPre(a.pre, b.pre)
	}
	return a.extra - b.extra
}

func (r Release) isBeta() bool { return r.Prerelease || parseVersion(r.Tag).pre != "" }

func boardOf(asset string) string {
	l := strings.ToLower(asset)
	if !strings.HasPrefix(l, "gp2040-ce_") || !strings.HasSuffix(l, ".uf2") {
		return ""
	}
	s := asset[:len(asset)-4]
	return s[strings.LastIndex(s, "_")+1:]
}
func (a Asset) board() string { return boardOf(a.Name) }
func (r Release) assetFor(board string) *Asset {
	for i := range r.Assets {
		if b := boardOf(r.Assets[i].Name); b != "" && strings.EqualFold(b, board) {
			return &r.Assets[i]
		}
	}
	return nil
}
func (r Release) boards() (out []string) {
	for _, a := range r.Assets {
		if b := boardOf(a.Name); b != "" {
			out = append(out, b)
		}
	}
	return
}

func pick(rs []Release, beta bool) *Release {
	var best *Release
	for i := range rs {
		r := &rs[i]
		v := parseVersion(r.Tag)
		if r.Draft || !v.ok || len(r.boards()) == 0 || (r.isBeta() && !beta) {
			continue
		}
		if best == nil || v.cmp(parseVersion(best.Tag)) > 0 {
			best = r
		}
	}
	return best
}

var webClient = &http.Client{Timeout: 3 * time.Minute}

func fetchReleases(ctx context.Context) ([]Release, error) {
	req, _ := http.NewRequestWithContext(ctx, "GET", releasesURL, nil)
	req.Header.Set("User-Agent", "GP2040-CE-Toolkit")
	req.Header.Set("Accept", "application/vnd.github+json")
	res, err := webClient.Do(req)
	if err != nil {
		return nil, errors.New("could not reach GitHub. Check your internet connection")
	}
	defer res.Body.Close()
	if res.StatusCode == 403 || res.StatusCode == 429 {
		return nil, errors.New("GitHub is limiting requests right now. Try again in an hour")
	}
	if res.StatusCode != 200 {
		return nil, fmt.Errorf("GitHub answered with error %d", res.StatusCode)
	}
	var rs []Release
	if err := json.NewDecoder(io.LimitReader(res.Body, 32<<20)).Decode(&rs); err != nil {
		return nil, errors.New("GitHub sent something unreadable")
	}
	return rs, nil
}

// nuke is Raspberry Pi's own flash eraser, the file their documentation's "flash_nuke" link leads
// to. One file covers RP2040 and RP2350. The version and checksum are fixed here, so the only thing
// that can ever run on someone's controller is the exact file this app was checked with.
var nuke = Asset{
	Name:   "nuke_universal.uf2",
	URL:    "https://github.com/raspberrypi/pico-sdk-prebuilts/releases/download/v2.3.1-0/nuke_universal.uf2",
	Size:   114688,
	Digest: "sha256:f3c3b6a62d2d7e944f336bc2ec73393f00adfbb56b6fa7440ba7ee3d5ad5b49d",
}

// nukePage is where anyone can look at that same file and its checksum for themselves.
const nukePage = "https://github.com/raspberrypi/pico-sdk-prebuilts/releases/tag/v2.3.1-0"

func download(ctx context.Context, a Asset, progress func(int)) ([]byte, error) {
	req, _ := http.NewRequestWithContext(ctx, "GET", a.URL, nil)
	req.Header.Set("User-Agent", "GP2040-CE-Toolkit")
	res, err := webClient.Do(req)
	if err != nil {
		return nil, errors.New("the download did not start. Check your internet connection")
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return nil, fmt.Errorf("the download failed with error %d", res.StatusCode)
	}
	var out []byte
	buf := make([]byte, 64<<10)
	for {
		n, err := res.Body.Read(buf)
		out = append(out, buf[:n]...)
		if len(out) > 32<<20 {
			return nil, errors.New("the download is far bigger than firmware should be")
		}
		if a.Size > 0 && progress != nil {
			progress(int(int64(len(out)) * 100 / a.Size))
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, errors.New("the download was cut off. Try again")
		}
	}
	if a.Size > 0 && int64(len(out)) != a.Size {
		return nil, errors.New("the download was cut off. Try again")
	}
	if h, ok := strings.CutPrefix(a.Digest, "sha256:"); ok {
		s := sha256.Sum256(out)
		if !strings.EqualFold(h, hex.EncodeToString(s[:])) {
			return nil, errors.New("the download does not match GitHub's checksum, so I threw it away")
		}
	}
	return out, nil
}

const rescueName = "force_webconfig.uf2"

// findRescue finds the newest final release that has the rescue file with a published checksum.
func findRescue(rs []Release) (*Release, *Asset) {
	var best *Release
	var file *Asset
	for i := range rs {
		r := &rs[i]
		v := parseVersion(r.Tag)
		if r.Draft || !v.ok || r.isBeta() || (best != nil && v.cmp(parseVersion(best.Tag)) <= 0) {
			continue
		}
		for j := range r.Assets {
			if as := &r.Assets[j]; as.Name == rescueName && strings.HasPrefix(as.Digest, "sha256:") {
				best, file = r, as
			}
		}
	}
	return best, file
}

func rescueInfo(rs []Release) obj {
	r, as := findRescue(rs)
	if as == nil {
		return nil
	}
	return obj{"tag": r.Tag, "page": r.Page, "sha256": strings.TrimPrefix(as.Digest, "sha256:")}
}

// boardOnNetwork reports whether this PC still has the network connection a controller in
// settings mode creates. The controller is always 192.168.7.1 and gives the PC an address beside it.
var boardOnNetwork = func() bool {
	as, _ := net.InterfaceAddrs()
	for _, a := range as {
		if n, ok := a.(*net.IPNet); ok {
			if ip := n.IP.To4(); ip != nil && ip[0] == 192 && ip[1] == 168 && ip[2] == 7 {
				return true
			}
		}
	}
	return false
}
