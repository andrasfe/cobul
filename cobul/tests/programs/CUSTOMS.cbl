       IDENTIFICATION DIVISION.
       PROGRAM-ID. CUSTOMS.
      *> A customs house.  What is declared is on the lines of one
      *> paper, each with the name of the goods and what is said of
      *> them.  When the paper is read to its end, each kind of goods
      *> is looked at for itself, one after the other: a run can answer
      *> for all of them, and a run for each would be two dozen.  With
      *> live beasts aboard nobody looks at what is left.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT PAPER ASSIGN TO 'PAPER'
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS PAPER-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD PAPER.
       01 PAPER-LINE.
          05 LINE-GOODS       PIC X(8).
          05 LINE-SAYS        PIC X(4).
       WORKING-STORAGE SECTION.
       01 PAPER-STATUS        PIC XX VALUE SPACES.
       01 PAPER-READ          PIC X VALUE 'N'.
       01 DUTY                PIC 9(6) VALUE 0.
       01 DECLARED.
          05 D-TEA              PIC X(4) VALUE SPACES.
          05 D-COFFEE           PIC X(4) VALUE SPACES.
          05 D-SALT             PIC X(4) VALUE SPACES.
          05 D-SUGAR            PIC X(4) VALUE SPACES.
          05 D-WINE             PIC X(4) VALUE SPACES.
          05 D-BEER             PIC X(4) VALUE SPACES.
          05 D-SILK             PIC X(4) VALUE SPACES.
          05 D-WOOL             PIC X(4) VALUE SPACES.
          05 D-LINEN            PIC X(4) VALUE SPACES.
          05 D-COTTON           PIC X(4) VALUE SPACES.
          05 D-COPPER           PIC X(4) VALUE SPACES.
          05 D-TIN              PIC X(4) VALUE SPACES.
          05 D-IRON             PIC X(4) VALUE SPACES.
          05 D-SILVER           PIC X(4) VALUE SPACES.
          05 D-GOLD             PIC X(4) VALUE SPACES.
          05 D-CLOCKS           PIC X(4) VALUE SPACES.
          05 D-BOOKS            PIC X(4) VALUE SPACES.
          05 D-MAPS             PIC X(4) VALUE SPACES.
          05 D-LAMPS            PIC X(4) VALUE SPACES.
          05 D-GLASS            PIC X(4) VALUE SPACES.
          05 D-PAPER            PIC X(4) VALUE SPACES.
          05 D-INK              PIC X(4) VALUE SPACES.
          05 D-SOAP             PIC X(4) VALUE SPACES.
          05 D-WAX              PIC X(4) VALUE SPACES.
          05 D-BEASTS           PIC X(4) VALUE SPACES.
       PROCEDURE DIVISION.
       AT-THE-GATE.
           OPEN INPUT PAPER
           PERFORM ONE-LINE UNTIL PAPER-READ = 'Y'
           CLOSE PAPER
           PERFORM LOOK-AT-GOODS
           DISPLAY 'DUTY ' DUTY
           STOP RUN.
       ONE-LINE.
           READ PAPER
             AT END
               MOVE 'Y' TO PAPER-READ
             NOT AT END
               EVALUATE LINE-GOODS
                 WHEN 'TEA'
                   MOVE LINE-SAYS TO D-TEA
                 WHEN 'COFFEE'
                   MOVE LINE-SAYS TO D-COFFEE
                 WHEN 'SALT'
                   MOVE LINE-SAYS TO D-SALT
                 WHEN 'SUGAR'
                   MOVE LINE-SAYS TO D-SUGAR
                 WHEN 'WINE'
                   MOVE LINE-SAYS TO D-WINE
                 WHEN 'BEER'
                   MOVE LINE-SAYS TO D-BEER
                 WHEN 'SILK'
                   MOVE LINE-SAYS TO D-SILK
                 WHEN 'WOOL'
                   MOVE LINE-SAYS TO D-WOOL
                 WHEN 'LINEN'
                   MOVE LINE-SAYS TO D-LINEN
                 WHEN 'COTTON'
                   MOVE LINE-SAYS TO D-COTTON
                 WHEN 'COPPER'
                   MOVE LINE-SAYS TO D-COPPER
                 WHEN 'TIN'
                   MOVE LINE-SAYS TO D-TIN
                 WHEN 'IRON'
                   MOVE LINE-SAYS TO D-IRON
                 WHEN 'SILVER'
                   MOVE LINE-SAYS TO D-SILVER
                 WHEN 'GOLD'
                   MOVE LINE-SAYS TO D-GOLD
                 WHEN 'CLOCKS'
                   MOVE LINE-SAYS TO D-CLOCKS
                 WHEN 'BOOKS'
                   MOVE LINE-SAYS TO D-BOOKS
                 WHEN 'MAPS'
                   MOVE LINE-SAYS TO D-MAPS
                 WHEN 'LAMPS'
                   MOVE LINE-SAYS TO D-LAMPS
                 WHEN 'GLASS'
                   MOVE LINE-SAYS TO D-GLASS
                 WHEN 'PAPER'
                   MOVE LINE-SAYS TO D-PAPER
                 WHEN 'INK'
                   MOVE LINE-SAYS TO D-INK
                 WHEN 'SOAP'
                   MOVE LINE-SAYS TO D-SOAP
                 WHEN 'WAX'
                   MOVE LINE-SAYS TO D-WAX
                 WHEN 'BEASTS'
                   MOVE LINE-SAYS TO D-BEASTS
                 WHEN OTHER
                   CONTINUE
               END-EVALUATE
           END-READ.
       LOOK-AT-GOODS.
           IF D-TEA = 'Q10'
             ADD 1 TO DUTY
           END-IF
           IF D-COFFEE = 'Q17'
             ADD 2 TO DUTY
           END-IF
           IF D-SALT = 'Q24'
             ADD 3 TO DUTY
           END-IF
           IF D-SUGAR = 'Q31'
             ADD 4 TO DUTY
           END-IF
           IF D-WINE = 'Q38'
             ADD 5 TO DUTY
           END-IF
           IF D-BEER = 'Q45'
             ADD 6 TO DUTY
           END-IF
           IF D-SILK = 'Q52'
             ADD 7 TO DUTY
           END-IF
           IF D-WOOL = 'Q59'
             ADD 8 TO DUTY
           END-IF
           IF D-LINEN = 'Q66'
             ADD 9 TO DUTY
           END-IF
           IF D-BEASTS = 'LIVE'
             DISPLAY 'NOT PAST HERE'
             STOP RUN
           END-IF
           IF D-COTTON = 'Q73'
             ADD 10 TO DUTY
           END-IF
           IF D-COPPER = 'Q80'
             ADD 11 TO DUTY
           END-IF
           IF D-TIN = 'Q87'
             ADD 12 TO DUTY
           END-IF
           IF D-IRON = 'Q94'
             ADD 13 TO DUTY
           END-IF
           IF D-SILVER = 'Q11'
             ADD 14 TO DUTY
           END-IF
           IF D-GOLD = 'Q18'
             ADD 15 TO DUTY
           END-IF
           IF D-CLOCKS = 'Q25'
             ADD 16 TO DUTY
           END-IF
           IF D-BOOKS = 'Q32'
             ADD 17 TO DUTY
           END-IF
           IF D-MAPS = 'Q39'
             ADD 18 TO DUTY
           END-IF
           IF D-LAMPS = 'Q46'
             ADD 19 TO DUTY
           END-IF
           IF D-GLASS = 'Q53'
             ADD 20 TO DUTY
           END-IF
           IF D-PAPER = 'Q60'
             ADD 21 TO DUTY
           END-IF
           IF D-INK = 'Q67'
             ADD 22 TO DUTY
           END-IF
           IF D-SOAP = 'Q74'
             ADD 23 TO DUTY
           END-IF
           IF D-WAX = 'Q81'
             ADD 24 TO DUTY
           END-IF
           CONTINUE.
