/* Site behaviour: mobile nav, copy buttons, scroll reveals. No dependencies. */
(function () {
  'use strict';

  var reduceMotion =
    window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ----------------------------------------------------------------------
     Header: shadow on scroll + mobile navigation
     ---------------------------------------------------------------------- */
  var header = document.querySelector('.site-header');
  if (header) {
    var onScroll = function () {
      header.classList.toggle('is-scrolled', window.scrollY > 8);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });

    var toggle = header.querySelector('.nav-toggle');
    var nav = header.querySelector('.nav');
    if (toggle && nav) {
      var setOpen = function (open) {
        header.classList.toggle('is-open', open);
        toggle.setAttribute('aria-expanded', String(open));
      };
      toggle.addEventListener('click', function (event) {
        event.stopPropagation();
        setOpen(!header.classList.contains('is-open'));
      });
      nav.addEventListener('click', function (event) {
        if (event.target.closest('a')) setOpen(false);
      });
      document.addEventListener('click', function (event) {
        if (!header.contains(event.target)) setOpen(false);
      });
      document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') setOpen(false);
      });
    }
  }

  /* ----------------------------------------------------------------------
     Copy buttons
     ---------------------------------------------------------------------- */
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.top = '-1000px';
      document.body.append(area);
      area.select();
      try {
        document.execCommand('copy') ? resolve() : reject(new Error('copy'));
      } catch (error) {
        reject(error);
      } finally {
        area.remove();
      }
    });
  }

  document.querySelectorAll('[data-copy]').forEach(function (button) {
    var label = button.querySelector('.copy__label') || button;
    var original = label.textContent;
    var timer = null;
    button.addEventListener('click', function () {
      var target = document.querySelector(button.getAttribute('data-copy'));
      if (!target) return;
      var text = target.textContent.replace(/\s+$/, '');
      copyText(text).then(
        function () {
          label.textContent = 'Copied';
          button.classList.add('is-copied');
          clearTimeout(timer);
          timer = setTimeout(function () {
            label.textContent = original;
            button.classList.remove('is-copied');
          }, 1600);
        },
        function () {
          label.textContent = 'Select & copy';
          setTimeout(function () {
            label.textContent = original;
          }, 1600);
        }
      );
    });
  });

  /* ----------------------------------------------------------------------
     Scroll reveals
     ---------------------------------------------------------------------- */
  var revealItems = Array.prototype.slice.call(
    document.querySelectorAll('.reveal')
  );
  if (!revealItems.length) return;

  if (reduceMotion || !('IntersectionObserver' in window)) {
    revealItems.forEach(function (item) {
      item.classList.add('is-in');
    });
    return;
  }

  var observer = new IntersectionObserver(
    function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          observer.unobserve(entry.target);
        }
      });
    },
    { rootMargin: '0px 0px -8% 0px', threshold: 0.08 }
  );

  revealItems.forEach(function (item) {
    observer.observe(item);
  });
})();
