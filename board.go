package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"time"
)

var boardURL = "http://192.168.7.1"

type Board struct {
	Version string `json:"version"`
	Config  string `json:"boardConfig"`
	Label   string `json:"boardConfigLabel"`
}

// Direct connection only: a system proxy must never see the controller's address.
var boardClient = &http.Client{Timeout: 15 * time.Second, Transport: &http.Transport{Proxy: nil, DisableKeepAlives: true}}

func boardGet(ctx context.Context, path string, wait time.Duration) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, wait)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, "GET", boardURL+path, nil)
	res, err := boardClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer res.Body.Close()
	b, err := io.ReadAll(io.LimitReader(res.Body, 4<<20))
	if err != nil {
		return nil, err
	}
	if res.StatusCode != 200 || !json.Valid(b) {
		return nil, fmt.Errorf("no usable answer from %s", path)
	}
	return b, nil
}

func findBoard(ctx context.Context) *Board {
	// A board that's genuinely there but momentarily busy (its single-threaded web server
	// already answering a browser tab, or just coming back from a Save/Reload) can be slower
	// than a bare network round trip - a too-tight timeout here reads as "unplugged" even
	// though it isn't, which is what sends someone back through the unplug-and-replug dance
	// for no real reason.
	b, err := boardGet(ctx, "/api/getFirmwareVersion", 3*time.Second)
	if err != nil {
		return nil
	}
	var d Board
	if json.Unmarshal(b, &d) != nil || d.Version == "" || d.Config == "" {
		return nil
	}
	return &d
}

func rebootToFlash(ctx context.Context) error {
	ctx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, "POST", boardURL+"/api/reboot", bytes.NewReader([]byte(`{"bootMode":2}`)))
	req.Header.Set("Content-Type", "application/json")
	res, err := boardClient.Do(req)
	if err != nil {
		return err
	}
	res.Body.Close()
	return nil
}

type obj = map[string]any

func hexColor(v any) any {
	if f, ok := v.(float64); ok {
		return fmt.Sprintf("#%06x", int64(f))
	}
	return v
}
func div(m obj, k string, by float64) {
	if f, ok := m[k].(float64); ok {
		m[k] = f / by
	}
}
func mul(m obj, k string, by float64) {
	if f, ok := m[k].(float64); ok {
		m[k] = f * by
	}
}
func keyMap(m obj) obj {
	out := obj{}
	for k, v := range m {
		if k != "keyboardButtonMask" {
			out[k] = obj{"key": v}
		}
	}
	return out
}

// sections mirrors GP2040-CE's own Backup page (v0.7.12 and v0.8.0), so the .gp2040
// file it produces loads on the controller's Backup and Restore page.
var sections = []struct {
	key, path string
	need      bool
	conv      func(obj) any
}{
	{"gamepad", "/api/getGamepadOptions", true, nil},
	{"pins", "/api/getPinMappings", true, nil},
	{"profiles", "/api/getProfileOptions", false, func(m obj) any { return m["alternativePinMappings"] }},
	{"display", "/api/getDisplayOptions", false, func(m obj) any {
		div(m, "splashDuration", 1000)
		div(m, "splashTextDuration", 1000)
		div(m, "displaySaverTimeout", 60000)
		return m
	}},
	{"splash", "/api/getSplashImage", false, nil},
	{"keyboard", "/api/getKeyMappings", false, func(m obj) any { return keyMap(m) }},
	{"profileKeyboard", "/api/getProfileKeyMappings", false, func(m obj) any {
		out := []any{}
		ps, _ := m["profiles"].([]any)
		for _, p := range ps {
			if q, ok := p.(obj); ok {
				out = append(out, keyMap(q))
			}
		}
		return out
	}},
	{"led", "/api/getLedOptions", false, nil},
	{"ledTheme", "/api/getCustomTheme", false, func(m obj) any {
		t := obj{}
		for k, v := range m {
			if b, ok := v.(obj); ok {
				t[k] = obj{"normal": hexColor(b["u"]), "pressed": hexColor(b["d"])}
			}
		}
		return obj{"hasCustomTheme": m["enabled"], "customTheme": t}
	}},
	{"ledAnimations", "/api/getAnimationProtoOptions", false, nil},
	{"ledLayout", "/api/getLightsDataOptions", false, nil},
	{"macros", "/api/getMacroAddonOptions", false, nil},
	{"heTrigger", "/api/getHETriggerCalibrations", false, nil},
	{"addons", "/api/getAddonsOptions", false, func(m obj) any {
		if k, ok := m["keyboardHostMap"].(obj); ok {
			m["keyboardHostMap"] = keyMap(k)
		}
		return m
	}},
}

type Backup struct {
	Dir    string `json:"dir"`
	Board  string `json:"board"`
	Ver    string `json:"version"`
	When   string `json:"when"`
	Count  int    `json:"count"`
	pins   obj
	config string
}

var unsafeRe = regexp.MustCompile(`[^A-Za-z0-9._-]+`)

// readSettings collects every group of settings in the shape the controller's Backup page uses.
func readSettings(ctx context.Context, step func(int)) (parts, pins obj, err error) {
	parts = obj{}
	modern := false // v0.8 and later renamed the LED section
	for i, s := range sections {
		raw, err := boardGet(ctx, s.path, 12*time.Second)
		step((i + 1) * 100 / (len(sections) + 1))
		var m obj
		if err != nil || json.Unmarshal(raw, &m) != nil || len(m) == 0 {
			if ctx.Err() != nil {
				return nil, nil, ctx.Err()
			}
			if s.need {
				return nil, nil, errors.New("could not read your " + s.key + " settings, so nothing was changed. Unplug the controller, plug it back in holding Start, and try again")
			}
			continue
		}
		if s.key == "pins" {
			pins = obj{}
			for k, v := range m {
				pins[k] = v
			}
		}
		if s.key == "ledAnimations" {
			modern = true
		}
		var v any = m
		if s.conv != nil {
			v = s.conv(m)
		}
		if v != nil {
			parts[s.key] = v
		}
	}
	if modern {
		parts["ledOptions"] = parts["led"]
		delete(parts, "led")
		if parts["ledOptions"] == nil {
			delete(parts, "ledOptions")
		}
	} else {
		if l, ok := parts["led"].(obj); ok {
			l["pledColor"] = hexColor(l["pledColor"])
		}
		if a, ok := parts["addons"].(obj); ok {
			a["turboLedColor"] = hexColor(a["turboLedColor"])
		}
	}
	return parts, pins, nil
}

func backupBoard(ctx context.Context, root string, b Board, step func(int)) (*Backup, error) {
	bk := &Backup{Board: b.Config, Ver: b.Version, When: time.Now().Format("Jan 2, 2006 at 3:04 PM")}
	parts, pins, err := readSettings(ctx, step)
	if err != nil {
		return nil, err
	}
	bk.pins = pins
	step(100)
	// Never ask for /api/getConfig here. The firmware builds a second copy of its whole config plus
	// one huge text in memory to answer it, runs out, and freezes until it is unplugged. That made
	// every restore after a safety backup fail. The groups read above are what a restore uses.
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	bk.Dir = filepath.Join(root, time.Now().Format("2006-01-02_15-04-05")+"_"+unsafeRe.ReplaceAllString(b.Config+"_"+b.Version, "-"))
	if err := os.MkdirAll(bk.Dir, 0o755); err != nil {
		return nil, errors.New("could not create the backup folder in your Documents")
	}
	js, _ := json.MarshalIndent(parts, "", "  ")
	files := map[string][]byte{"settings.gp2040": js}
	// What the screen really draws right now. settings.gp2040 only names a built-in layout, so
	// without this a backup using one could not be previewed later. Nice to have, never required.
	if lay, err := boardGet(ctx, "/api/getButtonLayouts", 10*time.Second); err == nil && json.Valid(lay) {
		files["screen-layout.json"] = lay
	}
	for n, d := range files {
		p := filepath.Join(bk.Dir, n)
		if err := os.WriteFile(p, d, 0o644); err != nil {
			return nil, errors.New("could not save the backup in your Documents")
		}
		back, err := os.ReadFile(p)
		if err != nil || !bytes.Equal(back, d) || len(back) < 3 {
			return nil, errors.New("the backup did not save correctly, so nothing was changed")
		}
	}
	bk.Count = len(parts)
	if findBoard(ctx) == nil && findBoard(ctx) == nil {
		return nil, errors.New("your settings are saved, but the controller stopped answering, so nothing was changed. Unplug it, plug it back in holding Start, and try again")
	}
	return bk, nil
}
