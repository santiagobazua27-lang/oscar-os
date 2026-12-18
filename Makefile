# Oscar OS — tareas habituales. No hay paso de compilación: el shell es HTML/CSS/JS
# estático (Preact + htm vendorizados) y oscard es Python 3 sin dependencias externas.
PREFIX     ?= /usr/local
LIBDIR     ?= $(PREFIX)/lib/oscar-os
BINDIR     ?= $(PREFIX)/bin
SESSIONDIR ?= $(PREFIX)/share/wayland-sessions
PYTHON     ?= python3

.PHONY: dev run test check assets install uninstall clean

dev:            ## oscard con carpeta personal de pruebas (.dev-home); abre el navegador
	$(PYTHON) -m oscard --dev --open

run:            ## oscard sobre tu carpeta personal real
	$(PYTHON) -m oscard --open

test:           ## pruebas de Python (unittest) y de JavaScript (node --test)
	$(PYTHON) -m unittest discover -s tests -t .
	node --test "tests/js/*.test.mjs"

check: test
	bash -n session/oscar-session session/oscar-session-inner session/oscar-hyprland-session session/oscar-hyprland-start session/oscarctl scripts/instalar.sh
	bash -n session/oscar-greeter-session session/oscar-configurar-inicio session/oscar-cage iso/construir.sh iso/airootfs/usr/local/bin/oscar-live-setup iso/airootfs/usr/local/bin/oscar-instalar
	bash -n rpi/construir-rpi.sh rpi/dentro-de-la-imagen.sh

assets:         ## regenera iconos y capturas del catálogo de demostración
	$(PYTHON) tools/gen_demo_assets.py

install:        ## instala en $(PREFIX) (usa sudo para /usr o /usr/local)
	install -d $(DESTDIR)$(LIBDIR) $(DESTDIR)$(BINDIR) $(DESTDIR)$(SESSIONDIR)
	cp -r oscard shell shellhost session greeter $(DESTDIR)$(LIBDIR)/
	find $(DESTDIR)$(LIBDIR) -name __pycache__ -prune -exec rm -rf {} +
	chmod 755 $(DESTDIR)$(LIBDIR)/session/oscar-session $(DESTDIR)$(LIBDIR)/session/oscar-session-inner \
	  $(DESTDIR)$(LIBDIR)/session/oscar-hyprland-session $(DESTDIR)$(LIBDIR)/session/oscar-hyprland-start \
	  $(DESTDIR)$(LIBDIR)/session/oscarctl $(DESTDIR)$(LIBDIR)/shellhost/oscar_shell_host.py \
	  $(DESTDIR)$(LIBDIR)/greeter/oscar_greeter.py $(DESTDIR)$(LIBDIR)/session/oscar-greeter-session \
	  $(DESTDIR)$(LIBDIR)/session/oscar-configurar-inicio $(DESTDIR)$(LIBDIR)/session/oscar-cage \
	  $(DESTDIR)$(LIBDIR)/shellhost/oscar_kiosk.py
	for s in oscar-session oscar-hyprland-session oscar-greeter-session; do \
	  sed "s|^OSCAR_DEFAULT_LIBDIR=.*|OSCAR_DEFAULT_LIBDIR=$(LIBDIR)   # instalado por make|" session/$$s > $(DESTDIR)$(BINDIR)/$$s; \
	  chmod 755 $(DESTDIR)$(BINDIR)/$$s; done
	printf '#!/bin/sh\nOSCAR_LIBDIR=%s exec %s/session/oscarctl "$$@"\n' "$(LIBDIR)" "$(LIBDIR)" > $(DESTDIR)$(BINDIR)/oscarctl
	chmod 755 $(DESTDIR)$(BINDIR)/oscarctl
	sed "s|^Exec=.*|Exec=$(BINDIR)/oscar-session|;s|^TryExec=.*|TryExec=$(BINDIR)/oscar-session|" session/oscar.desktop > $(DESTDIR)$(SESSIONDIR)/oscar.desktop
	sed "s|^Exec=.*|Exec=$(BINDIR)/oscar-hyprland-session|;s|^TryExec=.*|TryExec=$(BINDIR)/oscar-hyprland-session|" session/oscar-hyprland.desktop > $(DESTDIR)$(SESSIONDIR)/oscar-hyprland.desktop
	install -d $(DESTDIR)$(PREFIX)/share/xdg-desktop-portal
	install -m 644 session/oscar-portals.conf $(DESTDIR)$(PREFIX)/share/xdg-desktop-portal/oscar-portals.conf

uninstall:
	rm -rf $(DESTDIR)$(LIBDIR) $(DESTDIR)$(BINDIR)/oscar-session $(DESTDIR)$(BINDIR)/oscar-hyprland-session \
	  $(DESTDIR)$(BINDIR)/oscar-greeter-session \
	  $(DESTDIR)$(BINDIR)/oscarctl $(DESTDIR)$(SESSIONDIR)/oscar.desktop $(DESTDIR)$(SESSIONDIR)/oscar-hyprland.desktop \
	  $(DESTDIR)$(PREFIX)/share/xdg-desktop-portal/oscar-portals.conf

clean:
	find . -name __pycache__ -prune -exec rm -rf {} +
