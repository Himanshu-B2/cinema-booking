from datetime import date, time, timedelta
from decimal import Decimal
from io import BytesIO
import math
from pathlib import Path
import urllib.error
import urllib.request

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from booking.models import Movie, Showtime, Theater


MOVIES_DATA = [
    {
        'slug': 'dune-part-two',
        'title': 'Dune: Part Two',
        'description': (
            'Paul Atreides unites with Chani and the Fremen while seeking revenge against the '
            'conspirators who destroyed his family, facing a choice between love and the fate of the universe.'
        ),
        'genre': 'Sci-Fi',
        'duration_mins': 166,
        'language': 'English',
        'days_ago': 14,
        'rating': Decimal('8.6'),
        'poster_source_url': 'https://image.tmdb.org/t/p/w780/1pdfLvkbY9ohJlCjQH2CZjjYVvJ.jpg',
        'accent': (225, 29, 72),
        'bg_top': (45, 24, 16),
        'bg_bottom': (120, 62, 32),
        'tagline': 'LONG LIVE THE FIGHTERS',
    },
    {
        'slug': 'oppenheimer',
        'title': 'Oppenheimer',
        'description': (
            'The gripping story of theoretical physicist J. Robert Oppenheimer and his pivotal role '
            'in developing the first nuclear weapons during the Manhattan Project.'
        ),
        'genre': 'Drama',
        'duration_mins': 180,
        'language': 'English',
        'days_ago': 10,
        'rating': Decimal('8.5'),
        'poster_source_url': 'https://image.tmdb.org/t/p/w780/8Gxv8gSFCU0XGDykEGv7zR1n2ua.jpg',
        'accent': (234, 88, 12),
        'bg_top': (28, 25, 23),
        'bg_bottom': (124, 45, 18),
        'tagline': 'THE WORLD FOREVER CHANGES',
    },
    {
        'slug': 'inception',
        'title': 'Inception',
        'description': (
            'A skilled thief who steals corporate secrets through dream-sharing technology is offered '
            'a chance to erase his criminal history by planting an idea inside a target subconscious.'
        ),
        'genre': 'Thriller',
        'duration_mins': 148,
        'language': 'English',
        'days_ago': 7,
        'rating': Decimal('8.8'),
        'poster_source_url': 'https://image.tmdb.org/t/p/w780/ljsZTbVsrQSqZgWeep2B1QiDKuh.jpg',
        'accent': (14, 165, 233),
        'bg_top': (15, 23, 42),
        'bg_bottom': (30, 58, 138),
        'tagline': 'YOUR MIND IS THE SCENE OF THE CRIME',
    },
    {
        'slug': 'the-dark-knight',
        'title': 'The Dark Knight',
        'description': (
            'When the chaotic Joker emerges in Gotham City, Batman must confront one of the greatest '
            'psychological and physical tests of his ability to fight injustice.'
        ),
        'genre': 'Action',
        'duration_mins': 152,
        'language': 'English',
        'days_ago': 5,
        'rating': Decimal('9.0'),
        'poster_source_url': 'https://image.tmdb.org/t/p/w780/qJ2tW6WMUDux911r6m7haRef0WH.jpg',
        'accent': (59, 130, 246),
        'bg_top': (17, 24, 39),
        'bg_bottom': (51, 65, 85),
        'tagline': 'WHY SO SERIOUS?',
    },
    {
        'slug': 'spirited-away',
        'title': 'Spirited Away',
        'description': (
            'During her family move to the suburbs, a young girl wanders into a mystical world ruled '
            'by gods, witches, and spirits where humans are transformed into beasts.'
        ),
        'genre': 'Animation',
        'duration_mins': 125,
        'language': 'Japanese',
        'days_ago': 18,
        'rating': Decimal('8.9'),
        'poster_source_url': 'https://image.tmdb.org/t/p/w780/39wmItIWsg5sZMyRUHLkWBcuVCM.jpg',
        'accent': (16, 185, 129),
        'bg_top': (17, 45, 50),
        'bg_bottom': (30, 86, 92),
        'tagline': 'THE TUNNEL LED TO ANOTHER WORLD',
    },
    {
        'slug': 'interstellar',
        'title': 'Interstellar',
        'description': (
            'With humanity facing extinction on Earth, a team of explorers travels through a newly '
            'discovered wormhole in space to secure a habitable future for mankind.'
        ),
        'genre': 'Adventure',
        'duration_mins': 169,
        'language': 'English',
        'days_ago': 3,
        'rating': Decimal('8.7'),
        'poster_source_url': 'https://image.tmdb.org/t/p/w780/gEU2QniE6E77NI6lCU6MxlNBvIx.jpg',
        'accent': (245, 158, 11),
        'bg_top': (15, 23, 42),
        'bg_bottom': (71, 85, 105),
        'tagline': 'MANKIND WAS BORN ON EARTH',
    },
    {
        'slug': 'ramayana',
        'title': 'Ramayana',
        'description': (
            "An epic cinematic adaptation of Valmiki's Ramayana following Prince Rama of Ayodhya, "
            'Sita, and Lakshmana through fourteen years of exile and their legendary battle '
            'against Ravana of Lanka.'
        ),
        'genre': 'Mythology',
        'duration_mins': 185,
        'language': 'Hindi',
        'release_date': date(2026, 11, 6),
        'rating': Decimal('9.3'),
        'poster_ext': 'jpg',
        'custom_poster': True,
        'accent': (245, 180, 45),
        'bg_top': (38, 6, 12),
        'bg_bottom': (122, 18, 26),
        'tagline': 'DHARMA  •  DEVOTION  •  DESTINY',
    },
    {
        'slug': 'matrabhumi',
        'title': 'Matrabhumi',
        'description': (
            'A gripping patriotic drama celebrating courage, sacrifice, and unity as ordinary '
            'citizens rise together to protect their homeland against overwhelming odds.'
        ),
        'genre': 'Drama',
        'duration_mins': 155,
        'language': 'Hindi',
        'release_date': date(2026, 12, 11),
        'rating': Decimal('8.9'),
        'poster_ext': 'jpg',
        'preserve_local_poster': True,
        'accent': (234, 88, 12),
        'bg_top': (20, 32, 24),
        'bg_bottom': (124, 52, 18),
        'tagline': 'COURAGE  •  SACRIFICE  •  UNITY',
    },
]


def _load_cinema_font(size, bold=False):
    """Load an elegant serif/display font with safe cross-platform fallbacks."""
    candidates = [
        ('/System/Library/Fonts/Palatino.ttc', 2 if bold else 0),
        ('/System/Library/Fonts/Optima.ttc', 1 if bold else 0),
        ('/System/Library/Fonts/NewYork.ttf', 0),
        ('/System/Library/Fonts/Supplemental/Georgia Bold.ttf' if bold else '/System/Library/Fonts/Supplemental/Georgia.ttf', 0),
    ]
    for path_str, index in candidates:
        if Path(path_str).exists():
            try:
                return ImageFont.truetype(path_str, size=size, index=index)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _generate_custom_ramayana_poster(movie_data, destination_path):
    """Render a high-res 800x1200 royal gold, saffron, and deep crimson poster PNG."""
    width, height = 800, 1200
    image = Image.new('RGB', (width, height), (28, 4, 8))
    draw = ImageDraw.Draw(image)

    # Deep crimson gradient backdrop with warm saffron-gold center glow
    cx, cy = width // 2, 415
    max_dist = math.hypot(width, height) * 0.65
    for y in range(height):
        v_ratio = y / height
        base_r = 28 + int(82 * math.sin(v_ratio * math.pi) ** 0.85)
        base_g = 5 + int(16 * math.sin(v_ratio * math.pi))
        base_b = 10 + int(18 * (1 - v_ratio))
        draw.line([(0, y), (width, y)], fill=(base_r, base_g, base_b))

    glow = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    for radius in range(360, 10, -8):
        t = 1 - (radius / 360)
        alpha = int(18 * (t ** 1.6))
        color = (255, int(130 + 85 * t), int(20 + 40 * t), alpha)
        glow_draw.ellipse(
            [cx - radius, cy - radius, cx + radius, cy + radius],
            fill=color,
        )
    image = Image.alpha_composite(image.convert('RGBA'), glow).convert('RGB')
    draw = ImageDraw.Draw(image)

    gold = (232, 185, 72)
    bright_gold = (252, 221, 130)
    saffron = (242, 118, 28)
    crimson_dark = (42, 5, 11)
    ivory = (255, 245, 224)

    # Ornate royal gold double borders and corner diamonds
    draw.rectangle([26, 26, width - 26, height - 26], outline=gold, width=3)
    draw.rectangle([40, 40, width - 40, height - 40], outline=saffron, width=1)
    for corner_x, corner_y in [(40, 40), (width - 40, 40), (40, height - 40), (width - 40, height - 40)]:
        draw.polygon(
            [
                (corner_x, corner_y - 10),
                (corner_x + 10, corner_y),
                (corner_x, corner_y + 10),
                (corner_x - 10, corner_y),
            ],
            fill=bright_gold,
        )

    # Solar mandala rays behind the bow emblem
    for deg in range(0, 360, 15):
        rad = math.radians(deg)
        inner_r = 128 if deg % 30 == 0 else 148
        outer_r = 250 if deg % 30 == 0 else 210
        x1 = cx + int(math.cos(rad) * inner_r)
        y1 = cy + int(math.sin(rad) * inner_r)
        x2 = cx + int(math.cos(rad) * outer_r)
        y2 = cy + int(math.sin(rad) * outer_r)
        draw.line([(x1, y1), (x2, y2)], fill=saffron if deg % 30 else gold, width=2 if deg % 30 == 0 else 1)

    # Concentric royal rings
    draw.ellipse([cx - 175, cy - 175, cx + 175, cy + 175], outline=gold, width=3)
    draw.ellipse([cx - 156, cy - 156, cx + 156, cy + 156], outline=saffron, width=2)
    draw.ellipse([cx - 120, cy - 120, cx + 120, cy + 120], fill=crimson_dark, outline=bright_gold, width=2)

    # Stylized Kodanda bow and golden arrow in the center medallion
    draw.arc([cx - 95, cy - 108, cx + 55, cy + 108], start=295, end=65, fill=bright_gold, width=6)
    draw.line([(cx + 12, cy - 94), (cx + 12, cy + 94)], fill=ivory, width=2)
    draw.line([(cx - 86, cy), (cx + 92, cy)], fill=bright_gold, width=4)
    draw.polygon([(cx + 106, cy), (cx + 80, cy - 11), (cx + 86, cy), (cx + 80, cy + 11)], fill=bright_gold)
    draw.polygon([(cx - 86, cy), (cx - 104, cy - 9), (cx - 96, cy), (cx - 104, cy + 9)], fill=saffron)

    font_eyebrow = _load_cinema_font(20, bold=True)
    font_title = _load_cinema_font(84, bold=True)
    font_sub = _load_cinema_font(22, bold=False)
    font_meta = _load_cinema_font(18, bold=True)
    font_small = _load_cinema_font(16, bold=False)

    draw.text((cx, 92), 'VALMIKI\'S IMMORTAL EPIC', fill=bright_gold, font=font_eyebrow, anchor='mm')
    draw.line([(230, 118), (570, 118)], fill=saffron, width=2)
    draw.text((cx, 144), f"{movie_data['genre'].upper()}   •   RATED {movie_data['rating']} / 10", fill=ivory, font=font_meta, anchor='mm')

    # Main RAMAYANA cinema title with layered shadow for rich contrast
    title_y = 755
    for offset_x, offset_y, col in [(4, 5, (18, 2, 4)), (2, 2, (95, 15, 18))]:
        draw.text((cx + offset_x, title_y + offset_y), 'RAMAYANA', fill=col, font=font_title, anchor='mm')
    draw.text((cx, title_y), 'RAMAYANA', fill=bright_gold, font=font_title, anchor='mm')

    # Ornamental divider
    draw.line([(135, 835), (360, 835)], fill=gold, width=2)
    draw.polygon([(cx, 825), (cx + 10, 835), (cx, 845), (cx - 10, 835)], fill=saffron)
    draw.line([(440, 835), (665, 835)], fill=gold, width=2)

    draw.text((cx, 888), movie_data['tagline'], fill=ivory, font=font_sub, anchor='mm')
    draw.text(
        (cx, 955),
        'FROM THE KINGDOM OF AYODHYA TO THE SHORES OF LANKA',
        fill=saffron,
        font=font_small,
        anchor='mm',
    )

    # Bottom cinema strip
    draw.rectangle([140, 1020, width - 140, 1068], fill=(58, 10, 16), outline=gold, width=2)
    draw.text(
        (cx, 1044),
        f"{movie_data['language'].upper()}   |   {movie_data['duration_mins']} MINS   |   IN CINEMAS",
        fill=bright_gold,
        font=font_meta,
        anchor='mm',
    )
    draw.text((cx, 1115), 'EXPERIENCE IT IN IMAX & DOLBY ATMOS', fill=ivory, font=font_small, anchor='mm')

    save_format = 'JPEG' if Path(destination_path).suffix.lower() in ('.jpg', '.jpeg') else 'PNG'
    save_kwargs = {'quality': 92} if save_format == 'JPEG' else {'optimize': True}
    image.save(destination_path, format=save_format, **save_kwargs)


def _generate_fallback_poster(movie_data, destination_path):
    """Generate a crisp 600x900 JPG poster fallback using Pillow when offline."""
    width, height = 600, 900
    image = Image.new('RGB', (width, height), movie_data['bg_top'])
    draw = ImageDraw.Draw(image)

    r1, g1, b1 = movie_data['bg_top']
    r2, g2, b2 = movie_data['bg_bottom']
    for y in range(height):
        ratio = y / height
        r = int(r1 + (r2 - r1) * ratio)
        g = int(g1 + (g2 - g1) * ratio)
        b = int(b1 + (b2 - b1) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    accent = movie_data['accent']
    draw.rounded_rectangle([36, 36, width - 36, height - 36], radius=24, outline=(255, 255, 255), width=2)
    draw.ellipse([150, 170, 450, 470], outline=accent, width=4)
    draw.ellipse([195, 215, 405, 425], outline=(255, 255, 255), width=2)
    draw.polygon([(275, 285), (345, 320), (275, 355)], fill=(255, 255, 255))

    font_large = ImageFont.load_default(size=42)
    font_med = ImageFont.load_default(size=20)
    font_small = ImageFont.load_default(size=16)

    meta_text = f"{movie_data['genre'].upper()}  |  * {movie_data['rating']}"
    draw.text((width // 2, 95), meta_text, fill=accent, font=font_med, anchor='mm')

    title_upper = movie_data['title'].upper()
    words = title_upper.split()
    if len(words) > 2:
        mid = len(words) // 2
        lines = [' '.join(words[:mid]), ' '.join(words[mid:])]
    else:
        lines = [title_upper]

    title_y = 585
    for line in lines:
        draw.text((width // 2, title_y), line, fill=(255, 255, 255), font=font_large, anchor='mm')
        title_y += 54

    draw.line([(170, 690), (430, 690)], fill=accent, width=3)
    draw.text((width // 2, 740), movie_data['tagline'], fill=(226, 232, 240), font=font_small, anchor='mm')
    draw.text(
        (width // 2, 815),
        f"{movie_data['language'].upper()}  •  {movie_data['duration_mins']} MIN",
        fill=(148, 163, 184),
        font=font_small,
        anchor='mm',
    )

    image.save(destination_path, format='JPEG', quality=90)


def ensure_movie_poster(movie_data, refresh=False):
    """Fetch a real high-res poster into MEDIA_ROOT/posters/ or generate custom/fallback artwork."""
    posters_dir = Path(settings.MEDIA_ROOT) / 'posters'
    posters_dir.mkdir(parents=True, exist_ok=True)
    ext = movie_data.get('poster_ext', 'jpg')
    filename = f"{movie_data['slug']}.{ext}"
    poster_path = posters_dir / filename
    relative_field_path = f'posters/{filename}'
    media_url = f"{settings.MEDIA_URL}{relative_field_path}"

    if movie_data.get('preserve_local_poster') and poster_path.exists() and poster_path.stat().st_size > 0:
        return relative_field_path, media_url, 'local'

    if not refresh and poster_path.exists() and poster_path.stat().st_size > 10000:
        return relative_field_path, media_url, 'cached'

    if movie_data.get('custom_poster'):
        _generate_custom_ramayana_poster(movie_data, poster_path)
        return relative_field_path, media_url, 'custom'

    source_url = movie_data.get('poster_source_url')
    if source_url:
        try:
            req = urllib.request.Request(
                source_url,
                headers={'User-Agent': 'BookYourShow/2.0'},
            )
            with urllib.request.urlopen(req, timeout=8) as response:
                raw_bytes = response.read()
            with Image.open(BytesIO(raw_bytes)) as img:
                img.verify()
            poster_path.write_bytes(raw_bytes)
            return relative_field_path, media_url, 'downloaded'
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            pass

    _generate_fallback_poster(movie_data, poster_path)
    return relative_field_path, media_url, 'fallback'


class Command(BaseCommand):
    help = 'Populate the database with sample movies, real posters, theaters, and upcoming showtimes.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--clear',
            action='store_true',
            help='Delete existing movies, theaters, and showtimes before seeding.',
        )
        parser.add_argument(
            '--refresh-posters',
            action='store_true',
            help='Re-download poster images even if local files already exist.',
        )

    def handle(self, *args, **options):
        if options['clear']:
            Showtime.objects.all().delete()
            Theater.objects.all().delete()
            Movie.objects.all().delete()
            self.stdout.write(self.style.WARNING('Cleared existing movies, theaters, and showtimes.'))

        today = timezone.localdate()
        refresh_posters = options['refresh_posters']

        movies = []
        for item in MOVIES_DATA:
            poster_field_path, poster_url, poster_status = ensure_movie_poster(
                item,
                refresh=refresh_posters,
            )
            release_date = item.get('release_date') or (today - timedelta(days=item['days_ago']))
            movie, created = Movie.objects.update_or_create(
                title=item['title'],
                defaults={
                    'description': item['description'],
                    'genre': item['genre'],
                    'duration_mins': item['duration_mins'],
                    'language': item['language'],
                    'release_date': release_date,
                    'poster': poster_field_path,
                    'poster_url': poster_url,
                    'rating': item['rating'],
                },
            )
            movies.append(movie)
            action = 'Created' if created else 'Updated'
            self.stdout.write(f'{action} movie: {movie.title} (poster: {poster_status})')

        theaters_data = [
            {'name': 'Grand Lumiere IMAX', 'city': 'Mumbai', 'total_rows': 6, 'seats_per_row': 8},
            {'name': 'Starlight Multiplex', 'city': 'Bengaluru', 'total_rows': 6, 'seats_per_row': 8},
        ]
        theaters = []
        for t_data in theaters_data:
            theater, created = Theater.objects.update_or_create(
                name=t_data['name'],
                city=t_data['city'],
                defaults={
                    'total_rows': t_data['total_rows'],
                    'seats_per_row': t_data['seats_per_row'],
                },
            )
            theaters.append(theater)
            action = 'Created' if created else 'Updated'
            self.stdout.write(f'{action} theater: {theater}')

        time_slots = [
            (time(11, 30), Decimal('220.00')),
            (time(15, 15), Decimal('280.00')),
            (time(19, 30), Decimal('350.00')),
            (time(22, 15), Decimal('320.00')),
        ]
        custom_schedules = {
            'Ramayana': [
                (0, 0, time(11, 0), Decimal('320.00')),
                (0, 1, time(15, 0), Decimal('280.00')),
                (0, 0, time(18, 45), Decimal('450.00')),
                (0, 1, time(22, 0), Decimal('350.00')),
                (1, 1, time(11, 0), Decimal('280.00')),
                (1, 0, time(15, 0), Decimal('380.00')),
                (1, 1, time(18, 45), Decimal('360.00')),
                (1, 0, time(22, 0), Decimal('420.00')),
                (2, 0, time(11, 0), Decimal('320.00')),
                (2, 1, time(15, 0), Decimal('280.00')),
                (2, 0, time(18, 45), Decimal('450.00')),
                (2, 1, time(22, 0), Decimal('350.00')),
            ],
            'Matrabhumi': [
                (0, 0, time(12, 0), Decimal('280.00')),
                (0, 1, time(15, 30), Decimal('250.00')),
                (0, 0, time(19, 15), Decimal('420.00')),
                (1, 1, time(12, 0), Decimal('260.00')),
                (1, 0, time(15, 30), Decimal('340.00')),
                (1, 1, time(22, 15), Decimal('320.00')),
                (2, 0, time(19, 15), Decimal('420.00')),
                (2, 1, time(22, 15), Decimal('300.00')),
            ],
        }

        showtimes_created = 0
        standard_movies = [m for m in movies if m.title not in custom_schedules]
        for day_offset in range(3):
            show_date = today + timedelta(days=day_offset)
            for idx, movie in enumerate(standard_movies):
                theater_a = theaters[idx % len(theaters)]
                theater_b = theaters[(idx + 1) % len(theaters)]

                slot_1 = time_slots[(idx + day_offset) % len(time_slots)]
                slot_2 = time_slots[(idx + day_offset + 1) % len(time_slots)]
                slot_3 = time_slots[(idx + day_offset + 2) % len(time_slots)]

                schedule = [
                    (theater_a, slot_1[0], slot_1[1]),
                    (theater_a, slot_2[0], slot_2[1]),
                    (theater_b, slot_3[0], slot_3[1]),
                ]
                for theater, show_time, price in schedule:
                    _, created = Showtime.objects.get_or_create(
                        movie=movie,
                        theater=theater,
                        show_date=show_date,
                        show_time=show_time,
                        defaults={'ticket_price': price},
                    )
                    if created:
                        showtimes_created += 1

        movies_by_title = {m.title: m for m in movies}
        for title, custom_schedule in custom_schedules.items():
            custom_movie = movies_by_title.get(title)
            if not custom_movie:
                continue
            for day_offset, theater_idx, show_time, price in custom_schedule:
                show_date = today + timedelta(days=day_offset)
                theater = theaters[theater_idx]
                _, created = Showtime.objects.get_or_create(
                    movie=custom_movie,
                    theater=theater,
                    show_date=show_date,
                    show_time=show_time,
                    defaults={'ticket_price': price},
                )
                if created:
                    showtimes_created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Seed complete: {len(movies)} movies, {len(theaters)} theaters, '
                f'{showtimes_created} new showtimes created.'
            )
        )
