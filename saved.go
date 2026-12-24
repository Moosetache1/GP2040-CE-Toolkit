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

type Layout struct {
	Name     string    `json:"name"`
	Board    string    `json:"board"`
	Version  string    `json:"version"`
	Saved    time.Time `json:"saved"`
	Pins     obj       `json:"pins"`
	Profiles []any     `json:"profiles"`
}

const undoID = "_before-last-switch.json"

func nice(t time.Time) string { return t.Format("Jan 2, 2006 at 3:04 PM") }

// sameModel allows for v0.8.0 splitting the single Haute42COSMOX build into one per model.
func sameModel(a, b string) bool {
	const h = "haute42cosmox"
	a, b = strings.ToLower(a), strings.ToLower(b)
	return a == b || (a == h && strings.HasPrefix(b, h)) || (b == h && strings.HasPrefix(a, h))
}

func (a *App) layoutDir() string { return filepath.Join(a.root, "Layouts") }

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

func readLayout(p string) (*Layout, error) {
	b, err := os.ReadFile(p)
	if err != nil {
		return nil, errors.New("that layout is no longer there")
	}
	var l Layout
	if json.Unmarshal(b, &l) != nil || len(l.Pins) == 0 || l.Board == "" {
		return nil, errors.New("that layout file is damaged")
	}
	return &l, nil
}

func (a *App) refresh() {
	bs := listBackups(a.root)
	ls := []Saved{}
	es, _ := os.ReadDir(a.layoutDir())
	for _, e := range es {
		if filepath.Ext(e.Name()) != ".json" {
			continue
		}
		if l, err := readLayout(filepath.Join(a.layoutDir(), e.Name())); err == nil {
			ls = append(ls, Saved{ID: e.Name(), Name: l.Name, Board: l.Board, Ver: l.Version, When: nice(l.Saved), at: l.Saved})
		}
	}
	sort.Slice(ls, func(i, j int) bool {
		if u := ls[i].ID == undoID; u != (ls[j].ID == undoID) {
			return !u
		}
		return strings.ToLower(ls[i].Name) < strings.ToLower(ls[j].Name)
	})
	a.set(func(s *State) { s.Backups, s.Layouts = bs, ls })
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

func readButtons(ctx context.Context, b Board, name string) (*Layout, error) {
	p, err := getObj(ctx, "/api/getPinMappings")
	if err != nil {
		return nil, err
	}
	q, err := getObj(ctx, "/api/getProfileOptions")
	if err != nil {
		return nil, err
	}
	ps, ok := q["alternativePinMappings"].([]any)
	if !ok {
		return nil, errors.New("could not read the current profiles from the controller")
	}
	return &Layout{Name: name, Board: b.Config, Version: b.Version, Saved: time.Now(), Pins: p, Profiles: ps}, nil
}

func (a *App) writeLayout(id string, l *Layout) error {
	if err := os.MkdirAll(a.layoutDir(), 0o755); err != nil {
		return errors.New("could not create the Layouts folder")
	}
	b, _ := json.MarshalIndent(l, "", "  ")
	p := filepath.Join(a.layoutDir(), id)
	if err := os.WriteFile(p, b, 0o644); err != nil {
		return errors.New("could not save the layout")
	}
	if _, err := readLayout(p); err != nil {
		return errors.New("the layout did not save correctly")
	}
	return nil
}

// over lays the saved values on top of what the controller reports now, so settings
// added by newer firmware keep their current value.
func over(now any, saved obj) obj {
	out := obj{"profileLabel": "", "enabled": false}
	if n, ok := now.(obj); ok {
		for k, v := range n {
			out[k] = v
		}
	}
	for k, v := range saved {
		if v != nil {
			out[k] = v
		}
	}
	return out
}

// pinAction returns a pin's job. Pins that belong to an add-on or are reserved are not part of a layout.
func pinAction(v any) (float64, bool) {
	m, _ := v.(obj)
	f, ok := m["action"].(float64)
	return f, ok && f != 0 && f != -5
}

func pinDiffs(want, got obj) (n int) {
	for k, v := range want {
		if w, ok := pinAction(v); ok {
			if g, ok := pinAction(got[k]); ok && g != w {
				n++
			}
		}
	}
	return
}

func applyLayout(ctx context.Context, l, now *Layout) error {
	if err := boardPost(ctx, "/api/setPinMappings", over(now.Pins, l.Pins)); err != nil {
		return err
	}
	ps := []any{}
	for i, p := range l.Profiles {
		var cur any
		if i < len(now.Profiles) {
			cur = now.Profiles[i]
		}
		if m, ok := p.(obj); ok {
			ps = append(ps, over(cur, m))
		}
	}
	if len(ps) == 0 { // the controller cannot remove its last profiles, only switch them off
		for _, p := range now.Profiles {
			ps = append(ps, over(p, obj{"enabled": false}))
		}
	}
	if len(ps) > 0 {
		if err := boardPost(ctx, "/api/setProfileOptions", obj{"alternativePinMappings": ps}); err != nil {
			return err
		}
	}
	time.Sleep(1200 * time.Millisecond) // it writes to flash just after answering
	got, err := readButtons(ctx, Board{}, "")
	if err != nil {
		return errors.New("the layout was sent, but the controller did not answer the check afterward. Plug it back in holding Start and look at your buttons")
	}
	bad := pinDiffs(l.Pins, got.Pins)
	for i := range l.Profiles {
		if w, ok := l.Profiles[i].(obj); ok && i < len(got.Profiles) {
			if g, ok := got.Profiles[i].(obj); ok {
				bad += pinDiffs(w, g)
			}
		}
	}
	if bad > 0 {
		return fmt.Errorf("%d buttons did not change as expected. You can go back with the layout called Before last switch", bad)
	}
	return nil
}

func (a *App) useLayout(ctx context.Context, b Board, l *Layout) {
	a.set(func(s *State) { s.Step, s.Percent = "Switching to "+l.Name, 30 })
	now, err := readButtons(ctx, b, "Before last switch")
	if err == nil {
		err = a.writeLayout(undoID, now)
	}
	if err == nil {
		a.set(func(s *State) { s.Percent = 60 })
		err = applyLayout(ctx, l, now)
	}
	a.refresh()
	if err != nil {
		a.fail(err)
		return
	}
	a.log("Switched to layout %s", l.Name)
	a.set(func(s *State) {
		s.Phase, s.Step, s.Notice = "idle", "", "Switched to "+l.Name+". Unplug the controller and plug it back in normally to play."
	})
}

// runRestore saves the current settings, then lets the configurator's own Backup page load the
// chosen file (the window does that part), and finally reads everything back to check it.
func (a *App) runRestore(ctx context.Context, b Board, dir string) {
	a.set(func(s *State) { s.Step, s.Percent = "Saving your current settings first", 0 })
	bk, err := backupBoard(ctx, a.root, b, func(p int) { a.set(func(s *State) { s.Percent = p / 3 }) })
	if err != nil {
		a.fail(err)
		return
	}
	a.refresh()
	a.log("Saved your current settings first, in %s", bk.Dir)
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
	got, _, err := readSettings(ctx, func(p int) { a.set(func(s *State) { s.Percent = 88 + p/9 }) })
	if err != nil {
		a.fail(errors.New("your settings were sent, but the controller did not answer the check afterward. Plug it back in holding Start and look at your buttons"))
		return
	}
	ok, off, skipped := compareSettings(want, got)
	msg := fmt.Sprintf("Restored. I checked %d groups of settings and they match your backup.", len(ok))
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
	if name != "layoutsave" && name != "restorefail" && (id == "" || filepath.Base(id) != id || strings.ContainsAny(id, `/\:`)) {
		return "Choose one first."
	}
	if name == "restorefail" {
		if a.snapshot().Phase == "restoring" && a.sets.Load() == 0 {
			a.fail(errors.New("the configurator could not load the backup, so nothing was changed"))
		}
		return ""
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.s.Phase != "idle" {
		return "Finish what is running first."
	}
	if name == "layoutdelete" {
		if err := os.Remove(filepath.Join(a.layoutDir(), id)); err != nil {
			return "Could not delete that layout."
		}
		go a.refresh()
		return ""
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
			go a.runRestore(start("Saving your current settings first"), b, dir)
			return ""
		}
		return "That backup is no longer there."
	case "layoutsave":
		n := strings.Join(strings.Fields(str("name")), " ")
		if n == "" || len([]rune(n)) > 40 {
			return "Give the layout a name of up to 40 letters."
		}
		file := strings.Trim(unsafeRe.ReplaceAllString(n, "-"), "-.")
		if file == "" {
			file = fmt.Sprintf("layout-%d", time.Now().Unix())
		}
		file += ".json"
		for _, x := range a.s.Layouts {
			if strings.EqualFold(x.Name, n) || strings.EqualFold(x.ID, file) {
				return "You already have a layout with that name. Delete it first or pick another name."
			}
		}
		ctx := start("Saving your layout")
		go func() {
			l, err := readButtons(ctx, b, n)
			if err == nil {
				err = a.writeLayout(file, l)
			}
			a.refresh()
			if err != nil {
				a.fail(err)
				return
			}
			a.log("Saved layout %s", n)
			a.set(func(s *State) { s.Phase, s.Step, s.Notice = "idle", "", "Saved your buttons as "+n+"." })
		}()
	case "layoutuse":
		l, err := readLayout(filepath.Join(a.layoutDir(), id))
		if err != nil {
			return "Problem: " + err.Error() + "."
		}
		if !sameModel(l.Board, b.Config) {
			return "That layout is for a different controller model, " + l.Board + "."
		}
		go a.useLayout(start("Switching to "+l.Name), b, l)
	}
	return ""
}
