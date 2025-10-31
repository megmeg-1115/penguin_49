import pygame
import random
import sys
import math

# -----------------------
# 基本設定
# -----------------------
WIDTH, HEIGHT = 640, 360
FPS = 60

START_SPEED = 7         # ゲーム開始時のスクロール速度
MAX_SPEED   = 16        # 加速の上限
RAMP_TIME   = 30.0      # 何秒でMAX_SPEEDまで到達するか

GRAVITY = 0.5
JUMP_POWER = -10

PENGUIN_W = 60
PENGUIN_H = 32
START_LIVES = 3

INVINCIBLE_TIME = 30
COYOTE_TIME = 8

# 地形（坂のゆるい起伏）
SEGMENT_MIN_LEN = 200
SEGMENT_MAX_LEN = 380
GROUND_MIN_Y = 230
GROUND_MAX_Y = 310
FLOOR_THICKNESS = 80

# 障害物の出現タイミング
OBSTACLE_MIN_DIST = 450
OBSTACLE_MAX_DIST = 600

# 氷ブロック
BLOCK_W_MIN = 24
BLOCK_W_MAX = 44
BLOCK_H_MIN = 24
BLOCK_H_MAX = 36

# 敵ペンギン
ENEMY_W = 48
ENEMY_H = 26
ENEMY_EXTRA_SPEED = 4.0  # ステージの流れ + これ分さらに突っ込んでくる

SNOW_COUNT = 40

pygame.init()
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Penguin Slider")
clock = pygame.time.Clock()


def jp_font(size):
    path = pygame.font.match_font('meiryo,ms gothic,arial unicode ms')
    return pygame.font.Font(path, size)


FONT   = jp_font(18)
SMALL  = jp_font(14)
BIG    = jp_font(32)


class SnowParticle:
    """手前を舞う雪"""
    def __init__(self):
        self.reset()

    def reset(self):
        self.x = random.randint(0, WIDTH)
        self.y = random.randint(-HEIGHT, 0)
        self.vy = random.uniform(0.5, 1.5)
        self.size = random.randint(2, 4)

    def update(self):
        self.y += self.vy
        self.x += random.uniform(-0.2, 0.2)
        if self.y > HEIGHT:
            self.x = random.randint(0, WIDTH)
            self.y = random.randint(-50, 0)
            self.vy = random.uniform(0.5, 1.5)
            self.size = random.randint(2, 4)

    def draw(self, surf):
        pygame.draw.circle(surf, (255, 255, 255), (int(self.x), int(self.y)), self.size)


class BackgroundLayer:
    """
    遠景の雪山レイヤー。
    パララックス（遠いほどゆっくり流れる）で動かす。
    """
    def __init__(self):
        # 山を複数用意する（奥・中）
        # 山は「山のてっぺんから裾野に広がる三角～台形っぽい形」のポリゴン
        # 画面幅より横に長めに用意し、ループさせる
        self.mountains_far = self._gen_mountains(y_base=180, color=(200, 220, 235), roughness=40, height=80, width_span=400, count=3)
        self.mountains_mid = self._gen_mountains(y_base=220, color=(210, 230, 245), roughness=50, height=100, width_span=320, count=4)

    def _gen_mountains(self, y_base, color, roughness, height, width_span, count):
        """
        山グループを返す。
        それぞれ: { 'x': , 'poly': [(x,y),...], 'color': (r,g,b) }
        """
        group = []
        cur_x = 0
        for _ in range(count):
            peak_x = cur_x + random.randint(int(width_span*0.3), int(width_span*0.7))
            base_left = cur_x
            base_right = cur_x + width_span

            peak_y = y_base - random.randint(int(height*0.6), height)
            base_y = y_base + random.randint(-10, 10)

            # 少しガタガタした稜線を作る
            ridge = []
            steps = 6
            for i in range(steps+1):
                t = i/steps
                # xは山の裾から裾へ
                x_pos = base_left + (base_right - base_left)*t
                # yは頂点に近いほど高くなる
                # ベースは直線補間
                y_pos = base_y + (peak_y - base_y)*math.sin(t*math.pi)
                # ノイズで少し凹凸
                y_pos += random.randint(-roughness//4, roughness//4)
                ridge.append((x_pos, y_pos))

            # ポリゴン下部（裾を画面下方向に閉じる）
            poly = ridge[:]
            poly.append((base_right, HEIGHT))
            poly.append((base_left, HEIGHT))

            group.append({
                "x_offset": 0,  # スクロール用オフセット
                "base_left": base_left,
                "base_right": base_right,
                "poly_base": poly,  # あとでオフセットを足して描画
                "color": color,
                "span": width_span
            })

            cur_x += width_span
        return group

    def scroll(self, dx_far, dx_mid):
        # 遠い山と近い山で別のスピード
        for m in self.mountains_far:
            m["x_offset"] -= dx_far
        for m in self.mountains_mid:
            m["x_offset"] -= dx_mid

        # 左に抜けたら右に回す(ループ)
        for group in (self.mountains_far, self.mountains_mid):
            for m in group:
                # もし画面よりかなり左に行きすぎたら右側へ回す
                # 山の右端が画面左よりもさらに左(例えば -m["span"])なら移動
                right_edge = m["base_right"] + m["x_offset"]
                if right_edge < -m["span"]:
                    # 一番右側にある山を探す
                    max_right = max(g["base_right"] + g["x_offset"] for g in group)
                    shift = max_right - m["base_left"] + m["span"]
                    m["x_offset"] += shift

    def draw(self, surf):
        # 遠い山から描く
        for m in self.mountains_far:
            shifted = [(x + m["x_offset"], y) for (x,y) in m["poly_base"]]
            pygame.draw.polygon(surf, m["color"], shifted)

        for m in self.mountains_mid:
            shifted = [(x + m["x_offset"], y) for (x,y) in m["poly_base"]]
            pygame.draw.polygon(surf, m["color"], shifted)


class Terrain:
    """
    プレイヤーが走る雪面。
    points は [x, y] の列。画面の左に流す。
    """
    def __init__(self):
        self.points = []
        self._init_points()

    def _init_points(self):
        x = 0
        y = random.randint(GROUND_MIN_Y, GROUND_MAX_Y)
        while x < WIDTH + 600:
            seg_len = random.randint(SEGMENT_MIN_LEN, SEGMENT_MAX_LEN)
            ny = random.randint(GROUND_MIN_Y, GROUND_MAX_Y)
            for i in range(seg_len):
                t = i / seg_len
                cy = int(y + (ny - y) * t)
                self.points.append([x + i, cy])
            x += seg_len
            y = ny

    def scroll(self, dx):
        for p in self.points:
            p[0] -= dx

        # 左に消えた点は捨てる
        self.points = [p for p in self.points if p[0] > -50]

        # 右側を補う
        if self.points:
            x_start = self.points[-1][0]
            last_y  = self.points[-1][1]
        else:
            x_start = 0
            last_y = random.randint(GROUND_MIN_Y, GROUND_MAX_Y)

        while x_start < WIDTH + 600:
            seg_len = random.randint(SEGMENT_MIN_LEN, SEGMENT_MAX_LEN)
            ny = random.randint(GROUND_MIN_Y, GROUND_MAX_Y)
            for i in range(seg_len):
                t = i / seg_len
                cy = int(last_y + (ny - last_y) * t)
                self.points.append([x_start + i, cy])
            x_start += seg_len
            last_y = ny

    def get_ground_y_at(self, x_query):
        best_y = None
        best_dx = 999999
        for px, py in self.points:
            dx = abs(px - x_query)
            if dx < best_dx:
                best_dx = dx
                best_y = py
        if best_y is None:
            best_y = 280
        return best_y

    def draw_floor(self, surf):
        # 手前の雪の地面
        if len(self.points) < 2:
            return

        # 上の線（画面内だけ）
        upper = [(p[0], p[1]) for p in self.points if -50 <= p[0] <= WIDTH+50]
        if len(upper) < 2:
            return

        # 下の線（厚みぶん）
        lower = [
            (p[0], p[1] + FLOOR_THICKNESS)
            for p in reversed(self.points)
            if -50 <= p[0] <= WIDTH+50
        ]

        poly = upper + lower
        pygame.draw.polygon(surf, (220, 240, 255), poly)

        # 雪のハイライト線
        for i in range(len(upper) - 1):
            x1, y1 = upper[i]
            x2, y2 = upper[i+1]
            pygame.draw.line(surf, (255, 255, 255), (x1, y1 - 2), (x2, y2 - 2), 2)
            pygame.draw.line(surf, (210, 230, 255), (x1, y1 + 1), (x2, y2 + 1), 1)


def draw_sky(surf):
    # 空のグラデーション
    top_color = (235, 245, 255)
    bottom_color = (190, 220, 240)
    for y in range(HEIGHT):
        t = y / HEIGHT
        r = int(top_color[0]*(1-t) + bottom_color[0]*t)
        g = int(top_color[1]*(1-t) + bottom_color[1]*t)
        b = int(top_color[2]*(1-t) + bottom_color[2]*t)
        pygame.draw.line(surf, (r, g, b), (0, y), (WIDTH, y))


class PenguinPlayer:
    def __init__(self, terrain: Terrain):
        self.terrain = terrain
        ground_y_now = self.terrain.get_ground_y_at(120)
        self.x = 120
        self.y = ground_y_now - PENGUIN_H
        self.vy = 0
        self.on_ground = True

        self.lives = START_LIVES
        self.alive = True

        self.invincible_timer = 0
        self.coyote_timer = COYOTE_TIME

    def try_jump(self):
        if (self.on_ground or self.coyote_timer > 0) and self.alive:
            self.vy = JUMP_POWER
            self.on_ground = False
            self.coyote_timer = 0

    def reset_position_safely(self):
        ground_y_now = self.terrain.get_ground_y_at(120)
        self.x = 120
        self.y = ground_y_now - PENGUIN_H
        self.vy = 0
        self.on_ground = True
        self.coyote_timer = COYOTE_TIME

    def damage(self):
        if not self.alive:
            return
        if self.invincible_timer > 0:
            return

        self.lives -= 1
        self.reset_position_safely()
        self.invincible_timer = INVINCIBLE_TIME

        if self.lives <= 0:
            self.alive = False

    def update(self):
        if not self.alive:
            return

        if self.invincible_timer > 0:
            self.invincible_timer -= 1

        # 重力
        self.vy += GRAVITY
        self.y += self.vy

        # 接地判定
        ground_y_now = self.terrain.get_ground_y_at(self.x + PENGUIN_W/2)
        if self.y + PENGUIN_H >= ground_y_now:
            self.y = ground_y_now - PENGUIN_H
            self.vy = 0
            self.on_ground = True
            self.coyote_timer = COYOTE_TIME
        else:
            if self.coyote_timer > 0:
                self.coyote_timer -= 1
            self.on_ground = False

        # 上に飛びすぎ防止
        if self.y < 0:
            self.y = 0
            if self.vy < 0:
                self.vy = 0

        # 画面下に落ちすぎたらダメージ扱い（保険）
        if self.y > HEIGHT + 40:
            self.damage()

        if self.lives <= 0:
            self.alive = False

    def get_rect(self):
        return pygame.Rect(self.x, self.y, PENGUIN_W, PENGUIN_H)

    def draw(self, surf):
        body_w = PENGUIN_W
        body_h = PENGUIN_H
        belly_h = body_h * 0.45

        # 影（足元の落ち影）
        shadow_y = self.y + body_h - 4
        pygame.draw.ellipse(
            surf,
            (200, 220, 240),
            (self.x + 8, shadow_y, body_w - 16, 10),
        )

        # 本体（黒〜濃紺）
        body_rect = pygame.Rect(int(self.x), int(self.y), int(body_w), int(body_h))
        pygame.draw.ellipse(surf, (30, 30, 40), body_rect)

        # おなか（白）
        belly_rect = pygame.Rect(
            int(self.x + body_w * 0.15),
            int(self.y + body_h * 0.45),
            int(body_w * 0.6),
            int(belly_h),
        )
        pygame.draw.ellipse(surf, (240, 245, 255), belly_rect)

        # くちばし（右向き）
        beak_points = [
            (self.x + body_w * 0.8,  self.y + body_h * 0.5),
            (self.x + body_w * 1.0,  self.y + body_h * 0.53),
            (self.x + body_w * 0.8,  self.y + body_h * 0.58),
        ]
        pygame.draw.polygon(surf, (255, 180, 90), beak_points)

        # 目
        eye_x = self.x + body_w * 0.7
        eye_y = self.y + body_h * 0.4
        pygame.draw.circle(surf, (255, 255, 255), (int(eye_x), int(eye_y)), 4)
        pygame.draw.circle(surf, (0, 0, 0), (int(eye_x), int(eye_y)), 2)

        # ダメージ時の点滅（白っぽいフラッシュ）
        if self.invincible_timer > 0 and self.alive:
            flash_rect = pygame.Rect(int(self.x), int(self.y), int(body_w), int(body_h))
            s = pygame.Surface((flash_rect.w, flash_rect.h), pygame.SRCALPHA)
            s.fill((255, 255, 255, 90))
            surf.blit(s, (flash_rect.x, flash_rect.y))


class EnemyPenguin:
    """
    右からプレイヤー方向に突っ込んでくる敵。
    ステージスクロール速度 + ENEMY_EXTRA_SPEED で左に進む。
    """
    def __init__(self, x, terrain: Terrain):
        self.type = "enemy"
        self.w = ENEMY_W
        self.h = ENEMY_H
        self.x = x
        self.terrain = terrain
        gy = self.terrain.get_ground_y_at(self.x + self.w/2)
        self.y = gy - self.h

    def update(self, frame_speed):
        # プレイヤーに突撃するようにさらに速く左へ
        self.x -= (frame_speed + ENEMY_EXTRA_SPEED)

        # 地形の高さに沿わせる
        gy = self.terrain.get_ground_y_at(self.x + self.w/2)
        self.y = gy - self.h

    def offscreen(self):
        return self.x + self.w < 0

    def rect(self):
        return pygame.Rect(self.x, self.y, self.w, self.h)

    def draw(self, surf):
        # 敵は左向き（←側にくちばし）
        body_rect = pygame.Rect(int(self.x), int(self.y), int(self.w), int(self.h))
        pygame.draw.ellipse(surf, (60, 60, 70), body_rect)

        # おなか
        belly_rect = pygame.Rect(
            int(self.x + self.w * 0.3),
            int(self.y + self.h * 0.45),
            int(self.w * 0.5),
            int(self.h * 0.4),
        )
        pygame.draw.ellipse(surf, (230, 235, 240), belly_rect)

        # くちばし（左向き）
        beak_points = [
            (self.x + self.w * 0.2,  self.y + self.h * 0.5),
            (self.x + self.w * 0.0,  self.y + self.h * 0.53),
            (self.x + self.w * 0.2,  self.y + self.h * 0.58),
        ]
        pygame.draw.polygon(surf, (255, 200, 120), beak_points)

        # 目（少し小さく、警戒してる感じ）
        eye_x = self.x + self.w * 0.35
        eye_y = self.y + self.h * 0.4
        pygame.draw.circle(surf, (255, 255, 255), (int(eye_x), int(eye_y)), 3)
        pygame.draw.circle(surf, (0, 0, 0), (int(eye_x), int(eye_y)), 1)


class IceBlock:
    """
    地面に置かれた氷の障害物。ぶつかるとダメージ。
    """
    def __init__(self, x, terrain: Terrain):
        self.type = "block"
        self.w = random.randint(BLOCK_W_MIN, BLOCK_W_MAX)
        self.h = random.randint(BLOCK_H_MIN, BLOCK_H_MAX)
        self.x = x
        self.terrain = terrain
        gy = self.terrain.get_ground_y_at(self.x + self.w/2)
        self.y = gy - self.h

    def update(self, frame_speed):
        # このブロック自体は動かない想定なので
        # ステージスクロール分だけ左に流れる
        self.x -= frame_speed
        gy = self.terrain.get_ground_y_at(self.x + self.w/2)
        self.y = gy - self.h

    def offscreen(self):
        return self.x + self.w < 0

    def rect(self):
        return pygame.Rect(self.x, self.y, self.w, self.h)

    def draw(self, surf):
        base_rect = pygame.Rect(int(self.x), int(self.y), int(self.w), int(self.h))
        pygame.draw.rect(surf, (160, 200, 240), base_rect)

        highlight_rect = pygame.Rect(
            int(self.x), int(self.y),
            int(self.w), int(self.h * 0.5)
        )
        pygame.draw.rect(surf, (210, 235, 255), highlight_rect)

        pygame.draw.line(
            surf, (255, 255, 255),
            (self.x, self.y),
            (self.x + self.w, self.y), 2
        )

        crack_color = (230, 245, 255)
        pygame.draw.line(
            surf, crack_color,
            (self.x + self.w * 0.2, self.y + self.h * 0.3),
            (self.x + self.w * 0.8, self.y + self.h * 0.6), 1
        )
        pygame.draw.line(
            surf, crack_color,
            (self.x + self.w * 0.3, self.y + self.h * 0.6),
            (self.x + self.w * 0.6, self.y + self.h * 0.9), 1
        )


def generate_next_spawn_x(last_x):
    return last_x + random.randint(OBSTACLE_MIN_DIST, OBSTACLE_MAX_DIST)


def main():
    # 雪の粒
    snow_list = [SnowParticle() for _ in range(SNOW_COUNT)]

    while True:
        # 背景（雪山）
        bg = BackgroundLayer()

        # 地形とプレイヤー
        terrain = Terrain()
        player = PenguinPlayer(terrain)

        # 障害物（氷ブロック / 敵ペンギン）
        objects = []

        dist = 0
        game_over = False
        started = False

        survival_time_frames = 0  # 生きてる間の累計フレーム

        last_spawn_x = WIDTH + 200  # 次の障害物を置く予定位置（ステージ座標基準）

        while True:
            # イベント処理
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit()

                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        pygame.quit()
                        sys.exit()

                    if event.key == pygame.K_SPACE:
                        started = True
                        if player.alive:
                            player.try_jump()

                    if event.key == pygame.K_r and game_over:
                        break

            else:
                # 生きている間は時間カウント
                if started and player.alive:
                    survival_time_frames += 1

                # 経過秒
                survival_sec = survival_time_frames / FPS

                # 時間経過でスクロール速度が上がる
                t = min(survival_sec / RAMP_TIME, 1.0)
                frame_speed = START_SPEED + (MAX_SPEED - START_SPEED) * t

                # ゲームスタート前 or 死亡後は停止
                if not (started and player.alive):
                    frame_speed = 0

                if started and player.alive:
                    # 背景スクロール（パララックス）
                    # 遠い山は遅く、手前の山はちょっと速い
                    bg.scroll(dx_far=frame_speed * 0.2, dx_mid=frame_speed * 0.4)

                    # 地形を左に流す
                    terrain.scroll(frame_speed)

                    # プレイヤーの物理
                    player.update()

                    # 障害物の更新・衝突判定
                    p_rect = player.get_rect()
                    new_list = []
                    for obj in objects:
                        if obj.type == "enemy":
                            obj.update(frame_speed)
                        else:
                            obj.update(frame_speed)

                        if p_rect.colliderect(obj.rect()):
                            player.damage()

                        if not obj.offscreen():
                            new_list.append(obj)
                    objects = new_list

                    # スコア（距離）
                    dist += frame_speed / 10.0

                    # 新しい障害物の生成
                    if last_spawn_x < WIDTH + 300:
                        # 2種類を半々くらいで出す
                        if random.random() < 0.5:
                            objects.append(IceBlock(last_spawn_x, terrain))
                        else:
                            objects.append(EnemyPenguin(last_spawn_x, terrain))

                        last_spawn_x = generate_next_spawn_x(last_spawn_x)
                    else:
                        last_spawn_x -= frame_speed

                else:
                    # まだ動いてない or 死んだ後
                    if not player.alive:
                        game_over = True

                # ====== 描画パート ======
                # 1. 空
                draw_sky(screen)

                # 2. 遠景の山
                bg.draw(screen)

                # 3. 手前の地面
                terrain.draw_floor(screen)

                # 4. 障害物
                for obj in objects:
                    obj.draw(screen)

                # 5. プレイヤー
                player.draw(screen)

                # 6. 雪（いちばん上に舞う）
                for snow in snow_list:
                    snow.update()
                    snow.draw(screen)

                # 7. UI
                lives_text = FONT.render(f"LIVES: {player.lives}", True, (20, 30, 40))
                dist_text  = FONT.render(f"DISTANCE: {int(dist)} m", True, (20, 30, 40))
                speed_text = SMALL.render(f"SPEED: {frame_speed:.1f}", True, (20, 30, 40))
                screen.blit(lives_text, (10, 10))
                screen.blit(dist_text,  (10, 30))
                screen.blit(speed_text, (10, 48))

                if not started and not game_over:
                    msg1 = SMALL.render("SPACE: JUMP", True, (20, 30, 40))
                    msg2 = SMALL.render("PRESS SPACE TO START", True, (20, 30, 40))
                    screen.blit(msg1, (10, 70))
                    screen.blit(msg2, (10, 86))

                if game_over:
                    over1 = BIG.render("GAME OVER", True, (20, 30, 40))
                    over2 = FONT.render(f"DISTANCE: {int(dist)} m", True, (20, 30, 40))
                    over3 = SMALL.render("PRESS R TO RESTART", True, (20, 30, 40))
                    cx = WIDTH // 2
                    cy = HEIGHT // 2
                    screen.blit(over1, over1.get_rect(center=(cx, cy - 30)))
                    screen.blit(over2, over2.get_rect(center=(cx, cy)))
                    screen.blit(over3, over3.get_rect(center=(cx, cy + 24)))

                pygame.display.flip()
                clock.tick(FPS)
                continue  # for-eventループのelse継続

            # ここに来たら R が押されたのでループを抜けてリスタート
            break


if __name__ == "__main__":
    main()
