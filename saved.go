package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
)

// Saved is one backup or one button layout on disk.
type Saved struct {
	ID    string `json:"id"`
	Name  string `json:"name"`
	Board string `json:"board"`
	Ver   string `json:"version"`
	When  string `json:"when"`
	at    time.Time
}

func nice(t time.Time) string { return t.Format("Jan 2, 2006 at 3:04 PM") }

// sameModel allows for v0.8.0 splitting the single Haute42COSMOX build into one per model.
func sameModel(a, b string) bool {
	const h = "haute42cosmox"
	a, b = strings.ToLower(a), strings.ToLower(b)
	return a == b || (a == h && strings.HasPrefix(b, h)) || (b == h && strings.HasPrefix(a, h))
}

func modelsPath(root string) string { return filepath.Join(root, "model-choice.json") }

// loadModels reads back which exact board model the person picked last time their
// controller's reported name didn't match any release asset (e.g. a renamed/split model).
func loadModels(root string) map[string]string {
	m := map[string]string{}
	b, err := os.ReadFile(modelsPath(root))
	if err == nil {
		json.Unmarshal(b, &m)
	}
	return m
}

// rememberModel saves the person's manual model choice so they are never asked again for
// this same controller. Call with a.mu held (it is only ever called from inside act()).
func (a *App) rememberModel(config, chosen string) {
	if a.models == nil {
		a.models = map[string]string{}
	}
	a.models[config] = chosen
	if b, err := json.MarshalIndent(a.models, "", "  "); err == nil {
		os.WriteFile(modelsPath(a.root), b, 0o644)
	}
}

func listBackups(root string) (out []Saved) {
	es, _ := os.ReadDir(root)
	for _, e := range es {
		n := e.Name()
		if !e.IsDir() || len(n) < 22 {
			continue
		}
		at, err := time.ParseInLocation("2006-01-02_15-04-05", n[:19], time.Local)
		i := strings.LastIndex(n, "_")
		if err != nil || i < 20 {
			continue
		}
		if _, err := os.Stat(filepath.Join(root, n, "settings.gp2040")); err != nil {
			continue
		}
		out = append(out, Saved{ID: n, Name: nice(at), Board: n[20:i], Ver: n[i+1:], When: nice(at), at: at})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].at.After(out[j].at) })
	return
}

func (a *App) refresh() {
	bs := listBackups(a.root)
	a.set(func(s *State) { s.Backups = bs })
}

func boardPost(ctx context.Context, path string, v any) error {
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	if len(b) > 16*1024 { // the controller cannot take a bigger message
		return errors.New("this layout is too big for the controller to take in one go")
	}
	ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	req, _ := http.NewRequestWithContext(ctx, "POST", boardURL+path, bytes.NewReader(b))
	req.Header.Set("Content-Type", "application/json")
	res, err := boardClient.Do(req)
	if err != nil {
		return errors.New("the controller did not answer")
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return fmt.Errorf("the controller refused the change (error %d)", res.StatusCode)
	}
	return nil
}

func getObj(ctx context.Context, path string) (obj, error) {
	b, err := boardGet(ctx, path, 12*time.Second)
	if err != nil {
		return nil, errors.New("could not read the current buttons from the controller")
	}
	var m obj
	if json.Unmarshal(b, &m) != nil || len(m) == 0 {
		return nil, errors.New("could not read the current buttons from the controller")
	}
	return m, nil
}

// runRestore saves the current settings, then lets the configurator's own Backup page load the
// chosen file (the window does that part), and finally reads everything back to check it.
func (a *App) runRestore(ctx context.Context, b Board, dir string, skipBackup bool) {
	if skipBackup {
		a.log("Skipping the safety backup before restoring, at your request")
	} else {
		a.set(func(s *State) { s.Step, s.Percent = "Saving your current settings first", 0 })
		bk, err := backupBoard(ctx, a.root, b, func(p int) { a.set(func(s *State) { s.Percent = p / 3 }) })
		if err != nil {
			a.fail(err)
			return
		}
		a.refresh()
		a.log("Saved your current settings first, in %s", bk.Dir)
	}
	a.sets.Store(0)
	a.badSets.Store(0)
	a.set(func(s *State) {
		a.restore, s.Phase, s.Step, s.Percent = dir, "restoring", "Restoring your settings", 35
	})
	began, quiet, last := time.Now(), time.Now(), int32(0)
	for {
		time.Sleep(300 * time.Millisecond)
		if ph := a.snapshot().Phase; ph != "restoring" {
			return // the window reported that it could not start
		}
		n := a.sets.Load()
		if n != last || a.inflight.Load() > 0 {
			last, quiet = n, time.Now()
			a.set(func(s *State) { s.Percent = min(35+int(n)*5, 85) })
		}
		if n == 0 && time.Since(began) > 90*time.Second {
			a.fail(errors.New("the configurator did not start the restore, so nothing was changed"))
			return
		}
		if n > 0 && time.Since(quiet) > 4*time.Second {
			break
		}
	}
	a.set(func(s *State) { s.Phase, s.Step, s.Percent = "preparing", "Checking the result", 88 })
	raw, _ := os.ReadFile(filepath.Join(dir, "settings.gp2040"))
	var want obj
	json.Unmarshal(raw, &want)
	a.fixUSBID(ctx, want)
	got, _, err := readSettings(ctx, func(p int) { a.set(func(s *State) { s.Percent = 88 + p/9 }) })
	if err != nil {
		a.fail(errors.New("your settings were sent, but the controller did not answer the check afterward. Plug it back in holding Start and look at your buttons"))
		return
	}
	ok, off, skipped := compareSettings(want, got)
	msg := fmt.Sprintf("Restored. I checked %d groups of settings and they match your backup.", len(ok))
	for k := range want { // name the exact settings in the log, so "check these" can be followed up
		if g, has := got[k]; has {
			for _, d := range differences(want[k], g) {
				a.log("  Different after the restore: %s, %s", plain[k], d)
			}
		}
	}
	if len(off) > 0 {
		msg = fmt.Sprintf("Restored, but check these: %s. The other %d groups match your backup.", strings.Join(off, ", "), len(ok))
	}
	if len(skipped) > 0 {
		msg += " Not restored, because this firmware stores them differently: " + strings.Join(skipped, ", ") + "."
	}
	if a.badSets.Load() > 0 {
		msg += " The controller refused part of it."
	}
	a.log("%s", msg)
	a.set(func(s *State) {
		s.Phase, s.Step, s.Notice = "idle", "", msg+" Unplug the controller and plug it back in normally to play."
	})
}

var plain = map[string]string{"gamepad": "gamepad options", "pins": "button layout", "profiles": "profiles", "display": "display", "splash": "splash image", "keyboard": "keyboard keys",
	"profileKeyboard": "profile keyboard keys", "led": "LED settings", "ledOptions": "LED settings", "ledTheme": "LED theme", "ledAnimations": "LED animations", "ledLayout": "LED layout", "macros": "macros", "heTrigger": "Hall effect triggers", "addons": "add-ons"}

// fixUSBID puts back the two USB ID settings that the configurator's restore page loses. A backup
// holds them as hex text ("10C4"), the page sends that text on as it is, and the firmware reads text
// where it wants a number as zero. This sends the backup's own gamepad options once more with those
// two as numbers. They only matter with "override USB ID" on, but a restore should be a restore.
func (a *App) fixUSBID(ctx context.Context, want obj) {
	g, _ := want["gamepad"].(obj)
	send, need := obj{}, false
	for k, v := range g {
		send[k] = v
	}
	for _, k := range []string{"usbVendorID", "usbProductID"} {
		if t, ok := g[k].(string); ok {
			n, err := strconv.ParseUint(t, 16, 16)
			if err != nil {
				return
			}
			send[k] = n
			need = need || n != 0
		}
	}
	if !need {
		return
	}
	now, err := getObj(ctx, "/api/getGamepadOptions")
	if err != nil || (now["usbVendorID"] == g["usbVendorID"] && now["usbProductID"] == g["usbProductID"]) {
		return
	}
	if err := boardPost(ctx, "/api/setGamepadOptions", send); err != nil {
		a.log("  Could not put the USB ID back: %v", err)
		return
	}
	a.log("  Put the USB ID back, which the configurator's restore page had cleared")
}

// differences lists the settings inside one group that do not match the backup.
func differences(w, g any) (out []string) {
	if matches(w, g) {
		return nil
	}
	x, ok := w.(obj)
	y, ok2 := g.(obj)
	if !ok || !ok2 {
		return []string{"the whole group"}
	}
	for k, v := range x {
		if u, has := y[k]; has && !matches(v, u) {
			out = append(out, fmt.Sprintf("%.40s: backup %.60v, controller %.60v", k, v, u))
		}
	}
	sort.Strings(out)
	return out[:min(len(out), 20)]
}

func compareSettings(want, got obj) (ok, off, skipped []string) {
	for _, k := range []string{"pins", "profiles", "gamepad", "keyboard", "profileKeyboard", "macros", "addons", "display", "splash", "led", "ledOptions", "ledTheme", "ledAnimations", "ledLayout", "heTrigger"} {
		w, has := want[k]
		if !has {
			continue
		}
		g, has := got[k]
		if !has {
			skipped = append(skipped, plain[k])
		} else if matches(w, g) {
			ok = append(ok, plain[k])
		} else {
			off = append(off, plain[k])
		}
	}
	return
}

// matches checks every value in the backup that the controller still has.
func matches(w, g any) bool {
	switch x := w.(type) {
	case obj:
		y, ok := g.(obj)
		if !ok {
			return false
		}
		if f, isPin := x["action"].(float64); isPin {
			if h, ok := y["action"].(float64); ok && (f == 0 || f == -5 || h == 0 || h == -5) {
				return true // add-on and reserved pins follow the add-ons, not the layout
			}
		}
		for k, v := range x {
			if u, ok := y[k]; ok && !matches(v, u) {
				return false
			}
		}
		return true
	case []any:
		y, ok := g.([]any)
		if !ok || len(y) < len(x) {
			return false
		}
		for i := range x {
			if !matches(x[i], y[i]) {
				return false
			}
		}
		return true
	case float64:
		y, ok := g.(float64)
		return ok && math.Abs(x-y) < 1e-3
	}
	return w == g
}

func (a *App) actSaved(name string, str func(string) string) string {
	id := str("id")
	if name != "restorefail" && (id == "" || filepath.Base(id) != id || strings.ContainsAny(id, `/\:`)) {
		return "Choose one first."
	}
	if name == "restorefail" {
		if a.snapshot().Phase == "restoring" && a.sets.Load() == 0 {
			if why := str("why"); why != "" {
				a.log("  The restore page got stuck: %s", why[:min(len(why), 300)])
			}
			a.fail(errors.New("the configurator could not load the backup, so nothing was changed"))
		}
		return ""
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.s.Phase != "idle" {
		return "Finish what is running first."
	}
	if a.s.Board == nil {
		return "Plug the controller in holding Start first."
	}
	b := *a.s.Board
	start := func(step string) context.Context {
		ctx, c := context.WithCancel(context.Background())
		a.cancel = c
		a.s.Phase, a.s.Error, a.s.Notice, a.s.Step, a.s.Percent = "preparing", "", "", step, 0
		return ctx
	}
	switch name {
	case "restore":
		dir := filepath.Join(a.root, id)
		for _, x := range a.s.Backups {
			if x.ID != id {
				continue
			}
			if !sameModel(x.Board, b.Config) {
				return "That backup is from a different controller model, " + x.Board + "."
			}
			var o obj
			if raw, err := os.ReadFile(filepath.Join(dir, "settings.gp2040")); err != nil || json.Unmarshal(raw, &o) != nil || o["pins"] == nil {
				return "That backup file is missing or damaged."
			}
			skip := str("skip") == "1"
			step := "Saving your current settings first"
			if skip {
				step = "Restoring your settings"
			}
			go a.runRestore(start(step), b, dir, skip)
			return ""
		}
		return "That backup is no longer there."
	case "restoredisplay":
		// Restores only the screen (splash, contrast, saver timeout and the custom button
		// layout) by posting it straight to the controller - skipping the configurator's
		// own restore page, which a firmware update can reshape out from under the
		// Toolkit's automation (see runRestore). Narrower than "restore", but it is the one
		// piece this app fully controls and already tests, so it is the reliable fallback
		// when a full restore keeps timing out.
		dir := filepath.Join(a.root, id)
		for _, x := range a.s.Backups {
			if x.ID != id {
				continue
			}
			if !sameModel(x.Board, b.Config) {
				return "That backup is from a different controller model, " + x.Board + "."
			}
			ctx := start("Restoring your screen layout")
			go func() {
				err := restoreDisplayFromBackup(ctx, dir)
				if err != nil {
					a.fail(err)
					return
				}
				a.log("Restored the screen layout from %s", dir)
				a.set(func(s *State) {
					s.Phase, s.Step, s.Percent, s.Notice = "idle", "", 0, "Screen layout restored from backup. Unplug the controller and plug it back in normally to see it."
				})
			}()
			return ""
		}
		return "That backup is no longer there."
	}
	return ""
}
